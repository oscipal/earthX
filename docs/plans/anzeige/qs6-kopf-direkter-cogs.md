# QS-6 — Raster: Kopf direkter COGs zwischenspeichern, dazu F-A14b-3

- **Aufgabe:** Auftrag von Otto vom 21.12.2026, Kürzel QS-6, Stufe B: Plan mit Recherche und Fragen, danach Bau in
  höchstens zwei PRs (Merge-Commit). Anlass ist der Prüflauf `a14b-raster` vom 20.12.2026 zu A14b (#593, #594).
- **Teil 1:** Warme Kacheln eines direkt gelesenen COG brauchen 0–1 Anfrage an der Quelle (nur die Bytes der Kachel);
  der Kopf (IFDs, Übersichten, Kachel-Offsets) kommt aus einem Speicher je Prozess.
- **Teil 2:** F-A14b-3 (Otto, 20.12.2026, Antwort 1): Erkennt eine Nachprüfung bei einem direkt gelesenen Raster eine
  neue Fassung, bleibt der Block verborgen, bis die neue Fassung geprüft ist, längstens 7 Tage; danach endet er wie
  heute. Nicht für Kopien aus `display/`.
- **Stand 21.12.2026:** Otto hat F1–F5 mit 1 beantwortet (§9), F2 mit einer Bedingung: Das Übergehen ist ein Schalter des
  `tiler`. PR 1 (Kopf-Speicher, Prüfblock; [#603](https://github.com/oscipal/earthX/pull/603)) ist gemergt, PR 2
  (F-A14b-3, Migration 064) ist gebaut (§4.2, „Gebaut“).
- **Grundlage:** `KLAERUNGEN.md` B8 (mit Nachtrag M5-46) und B9; Plan A14 (`a14-raster-dateien.md` §3.2, §10b,
  Auslegung A3, F-A14b-3); `adr/0002`; Takt je Adresse (`plans/querschnitt/takt-je-adresse.md`); Code auf `main`
  (11aa2fd).
- **Keine Datenquelle abgerufen** (`adr/0002`). Gemessen wurde nur lokal, gegen eine synthetische COG auf einem
  Range-Server über die Loopback-Adresse. Gelesen wurden Quelltext und Doku von GDAL, rasterio, rio-tiler und titiler
  (§10).

Belegstufen wie in `adr/0039`: **M** gemessen (in dieser Sitzung lokal oder in Ottos Lauf, dann genannt), **P** im Repo
gelesen (mit Pfad), **S** aus einer Quelle (§10), **A** eigene Ableitung.

---

## 0. Kurzfassung

- **Ursache gefunden [M, S]:** GDAL hält sich seit 3.10 an `Cache-Control: no-cache` einer Antwort. Beim Schließen der
  Datei wirft es dann **alles** weg, was es zu dieser Adresse gespeichert hat: Größe und alle Bereiche. Lokal ergibt
  genau dieser Header die Zahl aus Ottos Lauf, 4–5 Anfragen je warmer Kachel. Ohne ihn braucht eine warme Kachel 0
  Anfragen. Mit `CPL_VSIL_CURL_HONOR_CACHE_CONTROL=NO` sind es wieder 0. Ob ge.ch den Header sendet, ist nicht gesehen
  (keine reale Quelle); der Prüfblock zeigt es (§5).
- **Vorschlag Teil 1 (F1 = 1):** Für direkte Raster übergeht GDAL `no-cache`. Dafür kommt der Schlüssel mit der
  Fassung dazu: Je Prozess merkt sich der `tiler` je Adresse die Fassung des Blocks und den Zeitpunkt. Bei einer neuen
  Fassung oder nach Ablauf der Laufzeit leert er den Speicher von GDAL für genau diese Adresse
  (`rasterio.cache.invalidate`), bevor die Kachel liest. Größe, Laufzeit, Zahl der Dateien und der Schalter sind
  Umgebungsvariablen des `tiler` (§3.1). Die Anfragen stellt
  GDAL wie heute, mit Prüfung der Adresse und Plätzen je Host und Adresse über `gateway`. Umfang etwa 300 Zeilen mit
  Tests.
- **Alternative (F1 = 2):** Ein Opener über `gateway.Gateway.get` mit eigenem Speicher, wie `readers/keyed.py`. Er prüft
  die Fassung an **jeder** Antwort, ist aber deutlich größer (§3.5).
- **Teil 2:** Migration 064, eine Markierung der neuen Fassung am Auftrag, die `RASTER_READY` für direkte Blöcke beachtet
  (§4).

---

## 1. Befund

### 1.1 Weg einer Kachel heute [P]

`GET /rasters/{id}/{z}/{x}/{y}.png` (`backend/earthx/api/listed_raster_route.py`):

1. `servable_block` löst den Block auf; für `direct` gilt `RASTER_READY` (`catalog/display_store.py`): Der Auftrag des
   Eintrags (`earthx_display_convert`) trägt dieselbe Fassung wie der Block.
2. `_draw_direct` baut den Pfad über `readers.cog.asset_path` (`check_url` der Policy `listed_raster`), hält einen Platz
   von Host und Adresse (`ReadSlots`, Takt je Adresse) und setzt `tile_gdal_options`.
3. `access.listed_raster.render_tile` öffnet die Datei **je Kachel neu** (`CogReader` → `rasterio.open` auf
   `/vsicurl/https://…`) und zeichnet mit rio-tiler.

Die Anfragen stellt GDAL selbst (KLAERUNGEN B8 Punkt 1); `gateway` prüft vorher die Adresse und zählt die Plätze. Was
zwischen zwei Öffnungen erhalten bleibt, liegt in GDAL: im Cache der Dateieigenschaften und im Bereichs-Cache von
`/vsicurl/` (`TILER_CURL_CACHE_BYTES`, 256 MB je Prozess, `gateway/gdal.py`). Beide sind nur nach der Adresse
geschlüsselt, nicht nach der Fassung (§2.1).

### 1.2 Zahlen [M, Ottos Lauf `a14b-raster`, 20.12.2026]

- Direkte COGs (ge.ch): erste kalte Kachel 4,4 s, warme Kacheln 0,36–5,8 s mit **4–5 Anfragen je warmer Kachel**.
- Kopien aus `display/`: Ansicht mit 12 Kacheln in 0,66 s.

### 1.3 Lokal nachgestellt [M, diese Sitzung]

Synthetische COG (4096 × 4096 `uint16`, Blöcke 512, DEFLATE, Übersichten, 37 MB) auf einem Range-Server über die
Loopback-Adresse. Gelesen wie im `tiler` (`tile_gdal_options`, rio-tiler `Reader.tile`, Datei je Kachel neu geöffnet),
gezählt mit `counting_gdal_lines`. Kacheln auf Stufe 8, 11 und 13, je kalt und zweimal warm:

| Antworten des Servers | kalt (z8 / z11 / z13) | warm |
|---|---|---|
| feste `ETag` und `Last-Modified` | 3 / 0 / 2 | 0 |
| `ETag` wechselt je Antwort | 3 / 0 / 2 | 0 |
| `Last-Modified` wechselt je Antwort | 3 / 0 / 2 | 0 |
| weder `ETag` noch `Last-Modified` | 3 / 0 / 2 | 0 |
| Weiterleitung `302` auf feste Adresse; mit neuer Signatur je Antwort | 3 / 0 / 2 | 0 |
| `Cache-Control: no-cache, no-store`; `no-store`; `max-age=0` | 3 / 0 / 2 | 0 |
| **`Cache-Control: no-cache`** | **4 / 4 / 5** | **4 / 4 / 5** |
| `Cache-Control: no-cache` mit `CPL_VSIL_CURL_HONOR_CACHE_CONTROL=NO` | 3 / 0 / 2 | 0 |
| dasselbe, Option per `rasterio.Env` in Threads eines Pools gesetzt | 3 / – / 2 | 0 |
| dasselbe, danach `rasterio.cache.invalidate(<Adresse>)` | wieder 3 | 0 |

Nur der genaue Wert `no-cache` löst es aus. Jede Kachel beginnt dann mit der Größe (`HEAD`), dem Kopf und den Bereichen
der Kachel. Das ist die Zahl aus Ottos Lauf. Ob ge.ch genau diesen Header sendet, misst erst der Prüfblock (§5).

---

## 2. Stand der Technik

### 2.1 GDAL `/vsicurl/` (3.12.2) [S]

- **Bereichs-Cache:** ein LRU je Prozess, Schlüssel Adresse und Offset auf 16 KB gerundet (`CPL_VSIL_CURL_CHUNK_SIZE`),
  Größe `CPL_VSIL_CURL_CACHE_SIZE`. Beide Werte liest GDAL einmal je Prozess (`cpl_vsil_curl.cpp` l. 133–214, Q1). Der
  Inhalt „may be reused after a file handle has been closed and reopen … until VSICurlClearCache() is called“ (Q2).
- **Dateieigenschaften:** ein LRU je Prozess, Schlüssel ist die Adresse: Größe, `ETag`, Zeit, Weiterleitung (Q1b
  `cpl_vsil_curl_class.h`). Eine `ETag` wird nur gespeichert, nie mit einer früheren verglichen. Eine Lebensdauer gibt
  es nicht; nur S3-artige signierte Weiterleitungen laufen ab (Q1).
- **Wann GDAL verwirft:** Hat ein Handle `m_bCached = false`, ruft sein Destruktor `InvalidateCachedData(url)` auf
  (l. 522–525). Das entfernt die Eigenschaften und alle Bereiche dieser Adresse (l. 4111 ff.). `m_bCached` wird falsch
  durch `CPL_VSIL_CURL_NON_CACHED` (l. 503, 3917 ff.) oder durch eine Antwort mit `Cache-Control` gleich `no-cache`,
  solange `CPL_VSIL_CURL_HONOR_CACHE_CONTROL` nicht `NO` ist (l. 1452–1458). GDAL liest diese Option bei jeder Antwort
  mit `CPLGetConfigOption`, also auch thread-lokal aus `rasterio.Env`. Neu seit 3.10.0: „/vsicurl/: honor
  'Cache-Control: no-cache' header“ (Q4, `NEWS.md` l. 2733). In `configoptions.rst` steht die Option nicht (Q3).
- **Gezielt leeren:** `VSICurlPartialClearCache(prefix)`, in rasterio als `rasterio.cache.invalidate(pattern)` (Q25b).
  Der Pfad eines Openers geht daran vorbei: „Responses from HTTP servers used by Rasterio's Python openers are not“
  gespeichert (ebd.).
- **Weitere Optionen** (Q2, Q3, Q7): `GDAL_INGESTED_BYTES_AT_OPEN` gilt je Öffnung; `/vsicurl/` holt ohnehin 16 KB.
  `GTIFF_USE_DEFER_STRILE_LOADING` (Vorgabe an) lädt Kachel-Offsets erst bei Bedarf. Das sind kleine Folgelesungen, die
  im Bereichs-Cache landen. `GDAL_HTTP_MULTIRANGE=SERIAL` hält die Bereiche im Cache; das ist im Kachelweg gesetzt
  (NM4-26). `VSI_CACHE` gilt nur je Handle.

### 2.2 rasterio, rio-tiler, titiler [S]

- **Offene Datasets:** Ein GDAL-Dataset darf nicht von mehreren Threads zugleich benutzt werden (Q12). Seit GDAL 3.10
  gibt es `GDAL_OF_THREAD_SAFE` (RFC 101, Q11), in rasterio ab 1.5.0 als `rasterio.open(..., thread_safe=True)` (Q16,
  Q17). Damit öffnet jeder Thread ein eigenes Dataset mit eigenem Block-Cache (Q11).
- **rio-tiler 9.4.6:** `Reader(dataset=…)` nimmt ein geöffnetes Dataset und schließt es nicht. Es gibt keinen eigenen
  Kopf-Cache (Q18).
- **titiler:** Die Seite zur Leistung empfiehlt `GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR`, `CPL_VSIL_CURL_CACHE_SIZE`
  (200 MB), `GDAL_CACHEMAX`, `VSI_CACHE` und `GDAL_HTTP_MERGE_CONSECUTIVE_RANGES`. Einen Kopf-Cache behandelt sie nicht
  (Q9). cogeo-mosaic speichert Listen von Assets mit `cachetools.TTLCache`, keine Köpfe (Q19).
- **Opener:** seit rasterio 1.4. Jeder Aufruf geht mit GIL durch Python; Sidecars sind nicht lesbar; mit
  `get_byte_ranges` übergibt GDAL mehrere Bereiche zugleich (Q24, Q25). Im Repo genutzt für Key-Hosts
  (`readers/keyed.py`, M5-46).
- **async-tiff/async-geotiff** (Development Seed, ohne GDAL) halten IFDs in einem eigenen Cache. Das Projekt ist noch
  im Alpha-Stadium (Q22, Q23); hier nur zur Kenntnis.
- **COG:** Bei `LAYOUT=IFDS_BEFORE_DATA` liegen alle IFDs am Anfang. Im Beispiel der Spezifikation (4096², 4
  Übersichten) passen sie in 6 KB (Q14, Q15). Eine sehr große Datei hat entsprechend große Tabellen der Offsets.

### 2.3 Wege zu einem Kopf-Speicher

| Weg | Wie | Anfragen warm | Fassung | Umfang [A] |
|---|---|---|---|---|
| a) GDAL einstellen, Fassung je Adresse merken (F1 = 1) | `no-cache` übergehen; bei neuer Fassung oder Ablauf `invalidate(Adresse)` | 0 | über den Schlüssel aus dem Block; Antworten prüft niemand | ~300 Zeilen |
| b) offene Datasets halten | Pool je Adresse und Fassung, Ausleihe je Thread oder `thread_safe=True` | 0 | wie a); dazu müssen die Caches von GDAL nach Adresse geleert werden | ~400 Zeilen; Threads, Dateihandles und `VSI_CACHE` je Handle zählen gegen den Speicher |
| c) Opener über `gateway` (F1 = 2) | eigener Speicher je Adresse und Fassung, wie `keyed` | 0 Kopf + 1 Kachel | an jeder Antwort (`ETag`, `Last-Modified`, Größe aus `Content-Range`) | ~550 Zeilen; Python je Lesung, Weiterleitungen neu zu regeln |
| d) Kopf in `/vsimem/`, Rest über `/vsicurl/` (`/vsisparse/`) | eigener Zusammenbau | 0–1 | über den Schlüssel | Bastelei, kaum belegt (Q3b) |

b) löst die Ursache nicht: Auch ein gehaltener Handle liest neue Bereiche über `/vsicurl/`, und `no-cache` verwirft sie
beim Schließen weiter. d) bringt gegenüber a) nichts.

---

## 3. Vorschlag Teil 1 (F1 = 1): GDAL einstellen, Fassung je Adresse merken

### 3.1 Bau [A]

- **`gateway/gdal.py`:** `listed_raster_gdal_options(policy)` = `tile_gdal_options(policy)` und
  `CPL_VSIL_CURL_HONOR_CACHE_CONTROL=NO`. Nur der Kachelweg direkter Raster setzt das, per `rasterio.Env` je Lesung.
  Volle Einträge, Kopien, der Zuschnitt und der Worker bleiben unverändert. Die GDAL-Konfiguration liegt damit weiter an
  einer Stelle (B8).
- **`readers/source_versions.py` (neu):** `SourceVersions`, ein Speicher je Prozess: je Adresse die Fassung des Blocks
  und der Zeitpunkt, an dem sie zuerst gelesen wurde. Höchstens `max_files` Einträge (LRU), unter einem Lock.
  `prepare(href, version)` vor jeder Kachel:
  - gleiche Fassung, jünger als die Laufzeit: **Treffer**, nichts zu tun;
  - unbekannte Adresse, andere Fassung oder abgelaufen: `rasterio.cache.invalidate(href)`, neuer Eintrag; gezählt als
    `new`, `changed` oder `expired`.
  So liest eine neue Fassung des Blocks nie Kopf oder Bereiche einer alten. Die Zähler (`hits`, `new`, `changed`,
  `expired`, `evicted`) haben keinen Bezug zu Adresse oder Eintrag.
- **Route:** `_draw_direct` ruft `service.versions.prepare(block.endpoint, block.version)` und liest mit
  `listed_raster_gdal_options`. Plätze und `check_url` bleiben wie heute.
- **`tiler`:** Der Lifespan legt `SourceVersions` aus der Umgebung an (F2, F3); eine falsche Angabe stoppt den Start und
  nennt nur den Namen der Variable. Ohne Speicher liest die Kachel wie heute.

  | Variable | Vorgabe | Bedeutung |
  |---|---|---|
  | `EARTHX_RASTER_IGNORE_NO_CACHE` | `on` | Schalter (F2): `on`/`off` (auch `1`/`0`, `true`/`false`); `off` liest wie vor QS-6 |
  | `EARTHX_TILER_CURL_CACHE_MB` | 256 | Bereichs-Cache von GDAL je Prozess; gilt für den ganzen Prozess, auch für Kopien und volle Einträge; GDAL liest ihn einmal je Prozess |
  | `EARTHX_RASTER_SOURCE_TTL_S` | 3600 | Laufzeit eines Eintrags |
  | `EARTHX_RASTER_SOURCE_FILES` | 512 | höchstens so viele Adressen; 0 schaltet den Speicher und damit das Übergehen aus |

  Das Übergehen gilt nur, wo der Speicher ist: Ohne Fassung je Adresse würde es die Lücke aus §3.3 öffnen.
- **Worker-Kern:** unberührt. Er setzt weder die Option noch einen Speicher und bleibt zustandslos (B9).

### 3.2 Was bleibt, wie es ist

- **Anfragen:** GDAL stellt sie wie heute über `/vsicurl/`. Die Adresse prüft `check_url` der Policy `listed_raster`.
  Jede Kachel hält einen Platz von Host und Adresse nach `hosts.yaml`; ist der Host auch Quelle eines vollen Eintrags,
  gilt der Zähler des Prozesses. `test_every_way_paced.py` bleibt grün und unverändert. Es kommt kein neuer Weg dazu, nur
  weniger Anfragen.
- **Anfragen je Kachel [A]:** erste Kachel einer Datei 3–4 wie heute; warm 0, solange Kopf und Bereiche im LRU liegen;
  eine Kachel mit neuen Bereichen 1–2; nach Ablauf der Laufzeit einmal wie kalt.
- **Kopien:** unverändert über die signierte URL (`_draw_copy`).

### 3.3 Grenzen dieses Wegs

- **Fassung nur aus dem Block:** Ersetzt die Quelle die Datei zwischen zwei Läufen, liest GDAL höchstens bis zum Ablauf
  der Laufzeit alten Kopf mit neuen Bytes. Danach liest es den neuen Kopf, und der nächste Lauf verbirgt den Block
  (Teil 2). Heute ist diese Lücke bei Quellen ohne `no-cache` unbegrenzt (A14 §11). Die Laufzeit begrenzt sie jetzt. Sie
  ganz zu schließen, geht nur mit c), wo jede Antwort geprüft wird (F1 = 2).
- **`no-cache` übergehen:** Die Quelle bittet, Gespeichertes vor Gebrauch neu zu prüfen. Geprüft wird hier je Lauf mit
  `HEAD` und je Prozess nach der Laufzeit, nicht je Kachel (F2). Der Schalter `EARTHX_RASTER_IGNORE_NO_CACHE=off`
  nimmt das ohne Code zurück. Das Übergehen macht nie mehr Anfragen, nur weniger.
- **Ein LRU für alles:** Kopf und Kachelbytes teilen sich den Bereichs-Cache mit Kopien und vollen Einträgen. Bei viel
  Last verdrängen Kacheln einen Kopf. Der Prüfblock zeigt die Trefferquote.
- **Zähler „Treffer“:** zählt, ob der Schlüssel passt, nicht ob GDAL die Bytes noch hat. Wie viele Anfragen wirklich
  nötig sind, zählt der Prüfblock aus den Zeilen von GDAL.

### 3.4 Prüfung im Betrieb

`python -m earthx.api.listed_raster_check` (§5) misst Anfragen je Kachel kalt und warm, getrennt nach Größe (`HEAD`)
und Bereichen. Für die Prüfung der Fassung liest der `tiler` keine Kopfzeilen; dafür reicht der Prüfblock.

### 3.5 Alternative c) (F1 = 2), kurz

Wie `readers/keyed.py`: GDAL bekommt einen Opener statt einer URL. Jede fehlende Spanne ist ein `GET` mit `Range` über
`Gateway.get` (Policy `listed_raster`, Plätze und Takt je Anfrage, robots.txt, keine Weiterleitung). Ein eigener LRU je
Prozess hält Größe und Kopf-Fenster unter `(Adresse, Fassung)`, die Kachelbytes nicht. Jede Antwort nennt `ETag`,
`Last-Modified` und in `Content-Range` die Größe. Daraus rechnet der Opener die Fassung wie die Probe
(`display_probe._raster_version`). Weicht sie ab, verwirft er den Eintrag und die Kachel antwortet `502`
(`source_changed`). Vorteile: Die Fassung wird an jeder Antwort geprüft, gezählt wird genau, und GDAL verbindet sich
für direkte Raster nicht mehr selbst (wie M5-46). Nachteile:

- Ein neuer Leseweg in Python mit GIL je Lesung.
- robots.txt kostet je Host und Prozess eine Anfrage, und Weiterleitungen enden in `502`.
- Liefert ein Host bei `HEAD` und `GET` verschiedene `ETag`, passt keine Kachel.
- Etwa 550 Zeilen.
- `keyed.py` bleibt getrennt, solange #599 die Datei ändert.

---

## 4. Vorschlag Teil 2: F-A14b-3

### 4.1 Lücke heute [P]

Die Nachprüfung (`discovery/display_raster.check_rasters`) findet mit `HEAD` eine neue Fassung und ruft
`request_convert`. Liegt der letzte Auftrag weniger als 7 Tage zurück (`MIN_DAYS_BETWEEN_VERSIONS`), antwortet sie
`kept`. Der Auftrag behält die alte Fassung, `RASTER_READY` bleibt wahr, und der Block bleibt sichtbar (A14 §10b,
Auslegung A3).

### 4.2 Bau

- **Migration 064** (nächste freie Nummer auf `main` und in den offenen PRs #599 und #601; vor dem Merge erneut prüfen):
  zwei Spalten in `earthx_display_convert`: `newer_version` (Muster wie `version`) und `newer_seen_at`. Bedingungen:
  beide gesetzt oder beide leer; `newer_version <> version`; nur bei `mode = 'direct'`. Rückweg in `down/064_….sql`.
  Ohne Migration ginge es nur, indem eine vorhandene Spalte (etwa die Fassung im Prüfergebnis) eine zweite Bedeutung
  bekommt. Diese Spalte nutzen Guard und Stapel; das wäre riskanter.
- **Merken:** `check_rasters` ruft bei `kept` für eine Fassung, die nicht die des Auftrags ist, `note_newer` auf (neu
  in `catalog/display_converts.py`). Die Funktion setzt beide Spalten, nur bei einem Auftrag mit `mode = 'direct'`.
  Der Kern läuft dafür nicht.
- **Löschen:** `_RESET` (neuer Auftrag, Wiederholung) und `confirm_convert` (die Quelle nennt wieder die Fassung des
  Auftrags) leeren beide Spalten.
- **Verbergen:** `RASTER_READY` verlangt für `direct` zusätzlich `c.newer_version IS NULL`. Route, Allowlist, Suche, A22
  und `earthx:display` teilen diese Regel und folgen ohne weitere Änderung. Kopien sind nicht betroffen.
- **„Längstens 7 Tage“ (F4):** 7 Tage nach dem letzten Auftrag fordert der nächste Lauf den Auftrag der neuen Fassung an,
  wie heute bei `requested`. `_RESET` leert dabei die Markierung. Der Block bleibt trotzdem verborgen, weil Block und
  Auftrag verschiedene Fassungen haben, bis der Auftrag geprüft ist. Danach gilt der heutige Weg: Ist die neue Fassung
  bestanden, zeigt der Block sie; schlägt sie fehl, endet der Block wie heute.
- **Fall „Auftrag läuft für eine dritte Fassung“:** Auch dann wird gemerkt. Wird der laufende Auftrag übernommen,
  bleibt der Block verborgen, bis die zuletzt gesehene Fassung geprüft ist. Nennt die Quelle wieder die Fassung des
  Auftrags, leert `confirm_convert` die Markierung.
- **Bericht:** Der Lauf zählt die Markierungen als `(direct, held_newer)` in der Zeile der Aufträge, wie `requested` und
  `kept`. Die Zeile „sichtbar, aber … ungeprüfte Fassung (F8)“ in `listed_raster_check` zählt sie über `RASTER_READY`
  mit.
- **Gebaut (PR 2, 22.12.2026):** wie oben, mit zwei Feinheiten. `held_newer` zählt nach dem Weg des Auftrags, dessen Block
  verborgen wird, `kept` weiter nach dem Weg, den die Sonde der neuen Fassung fand; ein direkter Block, dessen neue Datei
  Streifen hat, steht also als `convert kept` und `direct held_newer`. `note_newer` rührt `updated_at` nicht an, damit
  die Frist der Wiederholung eines Fehlers nicht verschoben wird. Der Zähler `no_cache` in `gateway/gdal.py` ist mit dem
  Prüfwerkzeug von PR 1 überflüssig geworden und entfernt. Ein Prüfblock ist nicht nötig: Die Integrationstests laufen
  den Weg über Lauf, Auftrag und `RASTER_READY` mit der echten Datenbank. `note_newer` fasst eine Zeile im Zustand
  `running` nie an (der Lauf ist eine lange Transaktion, ein Statement darauf hielte den Herzschlag des Workers an); der
  Block ist dann über den Versionsvergleich ohnehin verborgen, der nächste Lauf merkt die Fassung nach. Die Tabelle prüft
  nur, dass beide Spalten zusammen gesetzt sind; Weg und Fassung sichert `note_newer`, damit ein älteres Image nach einem
  Rollback des Images (das Schema bleibt) weiter Aufträge ersetzen kann. `RASTER_READY` zählt eine Markierung gleich der
  Fassung des Auftrags nicht.
- **Sichtbare direkte Blöcke (Entscheidung Otto, 22.12.2026):** Ein sichtbarer direkter Block mit bestandener Prüfung war
  erst nach `recheck_days` (30 Tage) wieder fällig; eine Fassung, die an Tag 3 wechselt, wäre erst bei der Rotation
  aufgefallen. Jetzt fragt der Lauf ihn **höchstens einmal je 7 Tage** (`MIN_DAYS_BETWEEN_VERSIONS`, gleiche Frist wie
  F4) per `HEAD`: Die Abfrage `_DUE` in `catalog/display_checks.py` nimmt einen Block der Art `raster` im Zustand
  `display_visible` mit Auftrag `direct`, `done` und `passed` auf, dessen letzte Prüfung älter als 7 Tage ist. Das ist
  derselbe Weg wie bei Blöcken in Prüfung: nur `HEAD` (die 16 KB nur bei einer neuen Fassung, wie dort), über `gateway`
  mit Takt, Plätzen und robots.txt, mit dem Budget des Laufs (`deadline`). Der Lauf zählt `all head_visible` (gefragt) und
  `all head_left` (fällig, vom Budget auf den nächsten Lauf geschoben; es wird nichts geschrieben, der Block bleibt
  fällig). Eine neue Fassung setzt die Markierung wie bei Blöcken in Prüfung. Kopien fragt der Lauf weiter nur bei der
  Rotation. Kosten: höchstens ein `HEAD` je sichtbarem direktem Block und Woche; solange eine neue Fassung wartet, ist
  die Prüfung `unchecked` und der Block wie bei jedem Block in Prüfung bei jedem Lauf fällig (höchstens bis zum Auftrag,
  also 7 Tage).
- **Bleibt (Otto, 22.12.2026, so in Ordnung):** Eine Quelle mit ständig neuer Fassung bleibt verborgen (folgt aus F4);
  scheitert die 16-KB-Probe nach dem `HEAD` vorübergehend, wird nichts gemerkt, der Block bleibt bis zum nächsten Lauf
  sichtbar.
- **Zusammenspiel mit Teil 1:** Ein verborgener Block liefert keine Kachel (`404`). Wird die neue Fassung übernommen,
  ändert sich `block.version`, und `prepare` leert den Speicher der Adresse, bevor die erste Kachel liest.

---

## 5. Prüfblock `a14b-raster`, erweitert

Der Block bleibt unter seinem Namen in `a14-raster-dateien.md` §10b; der PR ändert ihn dort (Aufruf mit neuer
PR-Nummer, Erwartung). Ein zweiter Block gleichen Namens entsteht nicht. `python -m earthx.api.listed_raster_check`
gibt zusätzlich aus:

- je Kachel der Stichprobe (kalt und warm) die **Anfragen an der Quelle** getrennt in Größe (`GetFileSize`) und Bereiche,
  dazu KB und Sekunden; je Ansicht (12 Kacheln zugleich) dasselbe in Summe;
- je Host, ob die Quelle `Cache-Control: no-cache` sendet (ja/nein): eine einzige `HEAD`-Anfrage je Host über `gateway`
  mit Policy und Plätzen des `tiler`; nur Ja/Nein bleibt, nie eine Kopfzeile. `CPL_CURL_VERBOSE` setzt das Werkzeug nicht
  (Otto, 22.12.: libcurl schriebe sonst signierte URLs, Kennungen und Cookies roh nach stderr); die Anfragen der Kacheln
  zählt es aus den Debug-Zeilen von GDAL, die nur an den Zähler gehen. Ein Test prüft die Ausgabe auf solche Muster, ein
  zweiter, dass kein Code unter `earthx` die Option einschaltet;
- je direkter Stichprobe die Kachel der mittleren Stufe **mit** und **ohne** Übergehen (Schalter), je kalt und warm,
  getrennt nach Größe und Bereichen;
- am Ende den **Speicher**: Treffer, `new`, `changed`, `expired`, `evicted`, die Trefferquote in Prozent (Treffer durch
  alle `prepare`) und die Größe des Bereichs-Caches, die der Prozess nutzt;
- je Host die Zahl der Adressen und der erlaubten Plätze wie heute.

Keine Kennung, Adresse, AOI, URL oder Kopfzeile in der Ausgabe. Erwartet: warm 0 Anfragen (höchstens 1 bei einer
Kachel mit neuen Bereichen); Trefferquote nach der ersten Kachel einer Datei nahe 100 %.

---

## 6. Tests

Standardsatz mit Fehlerfällen, fehlerhaften Eingaben und zweckfremder Nutzung. Alles läuft mit synthetischen Dateien
und einem Range-Server auf der Loopback-Adresse (wie `tests/earthx/readers/measure_keyed_cost.py`) oder erfundenen
Antworten, Hosts unter `example.org`:

- **`SourceVersions`:** Treffer, neue Fassung, Ablauf, LRU mit `max_files`, Lock unter Threads. Unsinnige Werte der
  Umgebung (negativ, kein Zahlwert, 0) brechen den Start ab oder schalten den Speicher ab, je nach Wert. Keine Adresse
  in Zählern, Fehlern oder `repr`.
- **Kachelweg gegen einen Server mit `Cache-Control: no-cache`:** warm 0 Anfragen. Neue Fassung im Block: Kopf neu
  gelesen. Nach Ablauf: Kopf neu gelesen. Kopien und volle Einträge achten weiter auf `no-cache` (die Option gilt nur
  thread-lokal im Kachelweg).
- **`gateway/gdal.py`:** Die neue Option steht nur in `listed_raster_gdal_options`, nicht in `gdal_options`,
  `crop_gdal_options` oder `process_gdal_options`.
- **F-A14b-3:** `kept` mit neuer Fassung merkt sie und verbirgt den direkten Block, die Kopie nicht. `confirmed` und
  `_RESET` leeren die Markierung. Die Migration läuft hin und zurück. `RASTER_READY` wirkt in Route, Suche und Zählung.
  Unsinnige Fassungen weist die Tabelle ab.
- **Prüfwerkzeug:** Ausgabe ohne Adresse und Kennung; Trefferquote bei 0 Aufrufen.
- **Wächter:** `test_every_way_paced.py`, `test_no_outbound_outside_gateway.py`, `test_module_boundaries.py` mit
  `lint-imports --config .importlinter`, `test_only_two_places_build_an_asset_path`,
  `test_migrations_stay_unchanged.py`, `test_plans_layout.py`, die Tests der Compose-Konfiguration.

Läufe nacheinander, nie zwei zugleich: `ruff check backend`, `pytest`, `lint-imports --config .importlinter` (mit
`PYTHONPATH=backend`).

---

## 7. Schnitt (F5)

| PR | Inhalt | Umfang [A] |
|---|---|---|
| 1 | Teil 1: Option, `SourceVersions`, Route, Lifespan, Konfiguration, Prüfwerkzeug und Prüfblock, Tests | ~300 Zeilen |
| 2 | Teil 2 (F-A14b-3): Migration 064, `note_newer`, `RASTER_READY`, Bericht, Tests | ~200 Zeilen |

Beide als Draft, Merge-Commit, gemergt nur von Otto. Die PRs hängen nicht voneinander ab. Mit F1 = 2 wird PR 1 etwa
550 Zeilen groß.

---

## 8. Risiken

- **Ursache nur lokal belegt:** Dass ge.ch `no-cache` sendet, ist geschlossen, nicht gesehen. Sendet es den Header
  nicht, bringt das Übergehen nichts. Der Speicher mit Fassung bleibt trotzdem richtig, und der Prüfblock (Vergleich
  mit und ohne Übergehen) zeigt die eigentliche Ursache.
- **Option undokumentiert:** `CPL_VSIL_CURL_HONOR_CACHE_CONTROL` steht im Code (l. 1455), nicht in `configoptions.rst`.
  Ein Test hält das Verhalten mit der Version von GDAL im Lock fest. Fällt die Option bei einem Update weg, wird er rot.
- **Speicher je Prozess:** Bei `N` Prozessen des `tiler` gilt die Grenze `N`-mal.
- **Größe des Bereichs-Caches** ändert sich nur mit einem Neustart; GDAL liest sie einmal je Prozess.

---

## 9. Fragen an Otto

*Antworten von Otto, 21.12.2026: F1–F5 = 1; F2 mit der Bedingung, dass das Übergehen ein Schalter des `tiler` ist
(Umgebungsvariable, Vorgabe an) und alle Anfragen im `gateway` mit Takt bleiben; F5 mit der Prüfung vor dem Merge, ob
064 frei ist; der Prüfblock gibt je Host aus, ob die Quelle `no-cache` sendet.*

**F1 — Welcher Weg für den Kopf-Speicher?**
1. GDAL übergeht `no-cache` nur im Kachelweg direkter Raster; der `tiler` merkt sich je Adresse Fassung und Zeitpunkt und
   leert den Speicher von GDAL für diese Adresse bei neuer Fassung oder nach Ablauf (§3) **(Empfehlung)**: behebt die
   lokal belegte Ursache mit dem kleinsten Eingriff, etwa 300 Zeilen
2. Opener über `gateway` mit eigenem Speicher und Prüfung der Fassung an jeder Antwort (§3.5): schließt auch die Lücke
   zwischen zwei Läufen, etwa 550 Zeilen, neuer Leseweg
3. Erst nur messen: Prüfblock mit Aufteilung der Anfragen, gebaut wird danach

**F2 — Darf der `tiler` für direkte Raster `Cache-Control: no-cache` der Quelle übergehen?**
1. Ja, weil die Fassung je Lauf mit `HEAD` geprüft wird und der Speicher eine begrenzte Laufzeit hat (§3.3)
   **(Empfehlung)**
2. Nein; dann bleibt nur F1 = 2, mit einer Prüfung der Fassung an jeder Kachel-Antwort

**F3 — Grenzen (Vorgaben, als Umgebung des `tiler` änderbar)?**
1. Bereichs-Cache 256 MB je Prozess wie heute, Laufzeit 1 h, höchstens 512 Dateien **(Empfehlung)**: Ein Kopf passt
   meist in wenige 16-KB-Fenster (Spezifikation: 6 KB für 4096² mit 4 Übersichten); nach 1 h liest eine Datei ihren Kopf
   einmal neu
2. 256 MB, Laufzeit 6 h, 2048 Dateien
3. andere Werte

**F4 — F-A14b-3: Was heißt „längstens 7 Tage; danach endet er wie heute“?**
1. Die Markierung gilt, bis der Lauf nach 7 Tagen den Auftrag der neuen Fassung anfordert. Ab dann gilt der heutige
   Weg: Der Block bleibt verborgen, bis die neue Fassung geprüft ist, und zeigt sie oder endet bei einem Fehlschlag
   (§4.2) **(Empfehlung)**
2. Nach 7 Tagen wird der Block wieder gezeigt, auch wenn die neue Fassung noch nicht geprüft ist

**F5 — Schnitt?**
1. Zwei PRs: PR 1 Kopf-Speicher mit Prüfblock, PR 2 F-A14b-3 mit Migration 064 (§7) **(Empfehlung)**
2. Ein PR mit beidem (~500 Zeilen)

---

## 10. Quellen

Abgerufen am 21.12.2026. Zeilen in `cpl_vsil_curl.cpp` sind am Tag v3.12.2 mit `grep -n` geprüft.

- Q1 GDAL `port/cpl_vsil_curl.cpp`, v3.12.2: <https://raw.githubusercontent.com/OSGeo/gdal/v3.12.2/port/cpl_vsil_curl.cpp>
  (l. 133–214 Größen, l. 503 und 3917 ff. `AllowCachedDataFor`, l. 522–525 Destruktor, l. 1452–1458 `Cache-Control`,
  l. 4111 ff. `InvalidateCachedData`)
- Q1b GDAL `port/cpl_vsil_curl_class.h`, v3.12.2: <https://raw.githubusercontent.com/OSGeo/gdal/v3.12.2/port/cpl_vsil_curl_class.h>
- Q2, Q3b GDAL `doc/source/user/virtual_file_systems.rst`, v3.12.2 (Abschnitte `/vsicurl/`, `/vsisparse/`,
  `/vsisubfile/`): <https://raw.githubusercontent.com/OSGeo/gdal/v3.12.2/doc/source/user/virtual_file_systems.rst>
- Q3 GDAL `doc/source/user/configoptions.rst`, v3.12.2: <https://raw.githubusercontent.com/OSGeo/gdal/v3.12.2/doc/source/user/configoptions.rst>
- Q4 GDAL `NEWS.md`, v3.12.2 (3.10.0, l. 2733): <https://raw.githubusercontent.com/OSGeo/gdal/v3.12.2/NEWS.md>
- Q7 GDAL `frmts/gtiff/gtiffdataset_read.cpp`, v3.12.2: <https://raw.githubusercontent.com/OSGeo/gdal/v3.12.2/frmts/gtiff/gtiffdataset_read.cpp>
- Q11 GDAL RFC 101: <https://raw.githubusercontent.com/OSGeo/gdal/v3.12.2/doc/source/development/rfc/rfc101_raster_dataset_threadsafety.rst>
- Q12 GDAL `doc/source/user/multithreading.rst`: <https://raw.githubusercontent.com/OSGeo/gdal/v3.12.2/doc/source/user/multithreading.rst>
- Q14 GDAL COG-Treiber: <https://raw.githubusercontent.com/OSGeo/gdal/v3.12.2/doc/source/drivers/raster/cog.rst>
- Q15 COG-Spezifikation: <https://raw.githubusercontent.com/cogeotiff/cog-spec/master/spec.md>
- Q16, Q17 rasterio 1.5.2 `__init__.py`, `docs/topics/concurrency.rst`, `CHANGES.txt`:
  <https://raw.githubusercontent.com/rasterio/rasterio/1.5.2/docs/topics/concurrency.rst>
- Q24 rasterio `docs/topics/vsi.rst`: <https://raw.githubusercontent.com/rasterio/rasterio/1.5.2/docs/topics/vsi.rst>
- Q25 rasterio `_vsiopener.pyx`: <https://raw.githubusercontent.com/rasterio/rasterio/1.5.2/rasterio/_vsiopener.pyx>;
  Q25b `rasterio/cache.pyx` (installiertes Paket 1.5.2, `invalidate`, `invalidate_all`)
- Q18 rio-tiler 9.4.6 `rio_tiler/io/rasterio.py`: <https://raw.githubusercontent.com/cogeotiff/rio-tiler/9.4.6/rio_tiler/io/rasterio.py>
- Q9 titiler, Leistung: <https://raw.githubusercontent.com/developmentseed/titiler/main/docs/src/advanced/performance_tuning.md>
- Q19 cogeo-mosaic `cache.py`: <https://raw.githubusercontent.com/developmentseed/cogeo-mosaic/main/cogeo_mosaic/cache.py>
- Q22 async-tiff README: <https://raw.githubusercontent.com/developmentseed/async-tiff/main/README.md>
- Q23 Development Seed, „Introducing async-geotiff“, 03.02.2026 (nur als Suchtreffer):
  <https://developmentseed.org/async-geotiff/latest/blog/2026/02/03/introducing-async-geotiff/>
- Repo: `backend/earthx/gateway/gdal.py`, `backend/earthx/api/listed_raster_route.py`,
  `backend/earthx/readers/keyed.py`, `backend/earthx/catalog/display_converts.py`,
  `backend/earthx/discovery/display_raster.py`, `backend/earthx/catalog/display_store.py`
