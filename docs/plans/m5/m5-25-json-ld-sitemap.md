# M5-25 — JSON-LD und Sitemap für die Datensätze

**Stand:** 29.11.2026, Fassung 2: Antworten Otto F1–F3 = 1 (§7a), Folge zu F1 (§9). Fassung 1: Plan mit Fragen an Otto, Stufe B.
**Grundlage:** `docs/plans/m5/m5-discovery-und-suche.md` §6.2 (M5-25), §7 Punkt 8; `architekturplan.md` §2 („EarthX bettet selbst JSON-LD ein“), §5 („Selbst auffindbar sein“); `adr/0024` K3/R7 (Prototyp-Einträge nie in Sitemap oder JSON-LD); `adr/0026` §9 (Google Dataset Search liest schema.org); `adr/0033` (gelistete Einträge, `link_hidden`).
**Rangfolge:** ENTSCHEIDUNGEN_2026-09-18.md > KLAERUNGEN.md > `m5-discovery-und-suche.md` > dieser Plan > CLAUDE.md.

## 1. Auftrag

Je Datensatz JSON-LD nach schema.org `Dataset` (Name, Beschreibung, Lizenz, Herausgeber, Raum- und Zeitausdehnung, Verteilungen, Schlagworte) und eine Sitemap, bei vielen Einträgen als Sitemap-Index mit höchstens 50 000 URLs je Datei. Die Seiten sind nur Englisch und ohne Hinweistexte. Keine AOI und keine Kennungen in Logs, keine ausgehenden Requests.

Abnahme (§7 Punkt 8): „JSON-LD je Datensatz und eine Sitemap werden ausgeliefert.“

## 2. Ausgangslage im Code

- Das Frontend ist eine Single-Page-App (React, Vite). `index.html` enthält nur `<div id="root">`, Inhalte entstehen im Browser. Es gibt keine Adresse je Datensatz: Der Data catalogue zeigt Details in lokalem Zustand (`DataCatalogue.tsx`, `shown`), die URL ändert sich nicht. Einziger URL-Parameter ist `?permalink=`.
- Volle Einträge liegen als YAML im Image; `catalog.datasets.registry()` liefert `DatasetConfig`, `catalog.collection.to_stac_collection()` daraus die STAC Collection, ohne Datenbank.
- Gelistete Einträge liegen nur in Postgres (`earthx_listed_entry`, KLAERUNGEN B13 Nachtrag 15.11.). Sichtbar ist nur `state = 'published'`; `link_hidden`, `in_review`, `tombstone` usw. sind unsichtbar (`listed_search.py`, Migration 037). Heute rund 88 000 sichtbare Einträge (FSDI, opendata.swiss, GovData).
- Prototyp-Einträge (`proto-…`, `legal_status: unclear`) laden nur lokal mit Schalter (`adr/0024`) und dürfen nie in Sitemap oder JSON-LD.
- Der Prozess `api` hat keine öffentliche Basisadresse. Ein Deployment gibt es erst mit M6; die Tiler-Adresse kommt aus `EARTHX_TILER_URL`, ausdrücklich nie aus dem `Host`-Kopf der Anfrage.
- Das Zugriffsprotokoll (`earthx.logging.RequestIdMiddleware`) schreibt Methode, Pfad, Status und Dauer, nie die Abfrage.

## 3. Stand der Technik: Wie sehen Crawler das JSON-LD sicher?

**Einschränkung der Recherche:** Aus der Cloud-Sitzung waren `developers.google.com`, `schema.org` und `www.sitemaps.org` nicht erreichbar (DNS-Fehler im Netz der Sitzung). Die Aussagen unten stützen sich auf Suchergebnisse zu diesen Seiten und auf bekanntes Fachwissen; die Wortlaute habe ich nicht an den geöffneten Seiten geprüft. Wer sie prüfen will: Die Quellen stehen in §3.6, oder die drei Hosts werden für eine spätere Sitzung freigegeben.

### 3.1 JavaScript-Rendering

- **Google** crawlt zuerst das HTML und rendert JavaScript später in einer zweiten Phase (Web Rendering Service mit aktuellem Chromium). Per JavaScript eingefügtes JSON-LD kann Google erkennen, aber verzögert und nur, wenn das Rendering gelingt (Zeit, blockierte Ressourcen, Fehler) [G1].
- **Dynamic Rendering** (Crawlern vorgerendertes HTML ausliefern, Nutzern die App) nennt Google seit 2022 ausdrücklich einen **Workaround, nicht empfohlen**. Empfohlen sind Server-Side Rendering, statisches Rendering oder Hydration [G2, S1, S2].
- **Bing** rendert JavaScript seit dem „evergreen Bingbot“ (2019, Edge-basiert) grundsätzlich, empfahl aber 2018 für große Seiten serverseitig vorgerendertes HTML, weil nicht jedes Framework zuverlässig rendert [B1, B2].
- **Andere Crawler und Aggregatoren** (Dataset-Indizes, Metadaten-Harvester, Link-Vorschauen): Für viele gibt es keine Zusage, dass sie JavaScript ausführen. EarthX’ eigener Harvester liest JSON-LD fremder Seiten ebenfalls nur aus dem HTML (`m5-67-harvest-automatisch.md` §4) — dieselbe Annahme gilt umgekehrt für Crawler, die EarthX lesen.

**Folgerung:** JSON-LD, das erst die App im Browser einfügt, ist nur für Google und mit Verzögerung sicher. Sicher für alle Crawler ist JSON-LD im **ausgelieferten HTML**. Das leistet eine kleine server-seitig gerenderte Seite je Datensatz.

### 3.2 Weiterleitung von der Seite in die App

- Google wertet einen **sofortigen Meta-Refresh als permanente Weiterleitung**, einen verzögerten als temporäre; JavaScript-Weiterleitungen werden erst beim Rendern ausgeführt und sollen nur genutzt werden, wenn serverseitige nicht gehen [G3]. Google-Mitarbeiter raten von JS-Weiterleitungen ab, weil andere Suchmaschinen sie nicht verstehen [S3, S4].
- Eine automatische Weiterleitung auf die App macht die Datensatzseite damit für Google zur Weiterleitung: indexiert würde das Ziel (die leere App-Hülle), das JSON-LD der Seite ginge verloren. Eine Weiterleitung nur für Browser, nicht für Crawler, ist Cloaking.
- **Empfehlung:** keine automatische Weiterleitung. Die Seite ist eine eigenständige, kanonische Seite mit sichtbarem Link „Open in EarthX“ (Frage F2).

### 3.3 schema.org `Dataset` bei Google

Google nutzt `Dataset`-Markup für Google Dataset Search [G4]. Felder, die dieser Plan setzt:

| Feld | Inhalt |
|---|---|
| `name`, `description` | Titel und Beschreibung des Eintrags (Google: Beschreibung 50–5000 Zeichen; länger wird gekürzt, kürzer bleibt, wie es ist — kein Ersatztext) |
| `url` | die eigene Seite (`{Basis}/datasets/{id}`), nur mit konfigurierter Basisadresse |
| `identifier`, `citation` | DOI als `https://doi.org/…` und Zitierweise, wo vorhanden |
| `keywords` | Schlagworte des Eintrags (deutsch und englisch, `adr/0026` F7) |
| `license` | URL der Lizenz; ohne URL die SPDX-Seite des Bezeichners |
| `creator` | Organisationen mit Rolle `producer` |
| `publisher` | Organisation mit Rolle `licensor`, sonst die erste mit `producer` |
| `isAccessibleForFree` | `true`, wenn kein Konto nötig ist (`access.account` = `none` oder `anonymous_token`) |
| `spatialCoverage` | `Place` mit `GeoShape.box` „S W N E“ (Breite Länge der Südwest-, dann der Nordost-Ecke) [G4] |
| `temporalCoverage` | ISO-8601-Intervall „Start/Ende“, offenes Ende als `..` [G4, S5] |
| `distribution` | `DataDownload` (§4.4) |
| `includedInDataCatalog` | `DataCatalog` „EarthX“ mit der Basisadresse |
| `isBasedOn` | nur gelistete Einträge: Link „Source“ zur Seite bei der Quelle (F1 Option 2/3) |

### 3.4 Sitemaps

- Höchstens **50 000 URLs und 50 MB unkomprimiert je Datei**; mehr wird aufgeteilt und über einen **Sitemap-Index** verbunden [G5, SM1].
- Google ignoriert `priority` und `changefreq`; `lastmod` nutzt Google nur, wenn es sich als verlässlich erweist [G5]. EarthX kennt für volle Einträge kein verlässliches Änderungsdatum, für gelistete nur den Tag der Freigabe; `lastmod` entfällt deshalb (Auslegung A5).
- Die Sitemap wird in `robots.txt` mit **absoluter URL** genannt; URLs einer Sitemap gehören zum selben Host wie die Sitemap [G5, SM1].

### 3.5 Fremde Metadaten in großer Zahl

Zu Seiten, die nur übernommene Metadaten zeigen, habe ich keine ausdrückliche Google-Aussage zu Dataset-Aggregatoren gefunden. Bekannt sind: Googles Spam-Richtlinien zu massenhaft erzeugten Seiten ohne eigenen Mehrwert („scaled content abuse“) [G6], und — nach Fachwissen, nicht an einer Quelle geprüft — dass Google Dataset Search Kopien desselben Datensatzes zusammenführt. Die Quellen der gelisteten Einträge (GovData, opendata.swiss, FSDI) veröffentlichen ihre Metadaten selbst. Das ist der Hintergrund von Frage F1.

### 3.6 Quellen (29.11.2026; keine Seite geöffnet, siehe Einschränkung oben)

Mit * markiert: in Suchergebnissen gefunden; ohne Markierung: Adresse aus Fachwissen, nicht abgerufen.

- [G1] Google Search Central, „Understand the JavaScript SEO basics“: https://developers.google.com/search/docs/crawling-indexing/javascript/javascript-seo-basics
- [G2]* Google Search Central, „Dynamic rendering as a workaround“: https://developers.google.com/search/docs/crawling-indexing/javascript/dynamic-rendering
- [G3]* Google Search Central, „Redirects and Google Search“: https://developers.google.com/search/docs/crawling-indexing/301-redirects
- [G4]* Google Search Central, „Dataset structured data“: https://developers.google.com/search/docs/appearance/structured-data/dataset
- [G5]* Google Search Central, „Build and submit a sitemap“ und „Manage your sitemaps with sitemap index files“: https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap, https://developers.google.com/search/docs/crawling-indexing/sitemaps/large-sitemaps
- [G6] Google Search Central, „Spam policies for Google web search“: https://developers.google.com/search/docs/essentials/spam-policies
- [SM1] sitemaps.org, Protokoll: https://www.sitemaps.org/protocol.html
- [B1]* Bing Webmaster Blog, Oktober 2018, „bingbot Series: JavaScript, Dynamic Rendering, and Cloaking“: https://blogs.bing.com/webmaster/october-2018/bingbot-Series-JavaScript,-Dynamic-Rendering,-and-Cloaking-Oh-My
- [B2]* Bing Webmaster Blog, Oktober 2019, „The new evergreen Bingbot“: https://blogs.bing.com/webmaster/october-2019/The-new-evergreen-Bingbot-simplifying-SEO-by-leveraging-Microsoft-Edge
- [S1]* Search Engine Roundtable, 2022: https://seroundtable.com/google-dynamic-rendering-workaround-33897.html
- [S2]* Search Engine Journal, 2022: https://www.searchenginejournal.com/google-no-rush-to-switch-away-from-dynamic-rendering/461763/
- [S3]* Search Engine Roundtable, 2021, JS-Weiterleitungen: https://www.seroundtable.com/google-javascript-redirects-search-engines-30950.html
- [S4]* Search Engine Roundtable, Meta-Refresh: https://www.seroundtable.com/google-meta-refresh-type-redirects-19824.html
- [S5] schema.org `temporalCoverage`: https://schema.org/temporalCoverage

## 4. Entwurf

### 4.1 Adressen (alle im Prozess `api`, ohne Datenbank für volle Einträge)

| Adresse | Antwort |
|---|---|
| `GET /datasets/{id}` | kleine HTML-Seite mit JSON-LD; `404` für unbekannte, Prototyp-, ausgeschiedene und (bei F1 = 1) gelistete Einträge |
| `GET /sitemap.xml` | Sitemap-Index, immer (auch bei einer einzigen Teildatei) |
| `GET /sitemaps/datasets-{n}.xml` | Teildatei `n` (ab 1), höchstens 50 000 URLs |
| `GET /robots.txt` | `Sitemap:` mit absoluter URL, Sperre der Schnittstellen (§4.5) |

Sitemap und `robots.txt` brauchen absolute URLs. Die Basisadresse kommt aus der neuen Einstellung `EARTHX_PUBLIC_URL` (z. B. `http://localhost:5173` lokal, im Deployment die öffentliche Adresse), **nie aus dem `Host`-Kopf** — dieselbe Regel wie bei `EARTHX_TILER_URL`. Ist sie leer, antworten Sitemap und `robots.txt` mit `404`, und die Datensatzseite lässt `url`, `canonical` und `includedInDataCatalog.url` weg. Ein ungültiger Wert (Schema nicht `http`/`https`, Abfrage, Fragment, Zugangsdaten) stoppt den Start mit dem Namen der Variable, ohne ihren Wert.

Im Entwicklungsserver leitet Vite die vier Adressen wie `/stac` an `api` weiter. Im Deployment (M6) muss der vorgeschaltete Proxy dieselben Pfade an `api` geben; das steht als Punkt in §8.

### 4.2 Seite je Datensatz

Nur Englisch, keine Hinweistexte, nur Daten des Eintrags:

- `<title>` „{Titel} – EarthX“, `<meta name="description">` (gekürzte Beschreibung), `<link rel="canonical">`, `<meta name="robots">` nicht gesetzt (indexierbar).
- Sichtbar: Überschrift (Titel), Beschreibung, eine Tabelle mit „Provider“, „License“ (Link), „Spatial extent“, „Temporal extent“, „DOI“ wo vorhanden, und der Link „Open in EarthX“ (Ziel nach F3). Schlagworte nur im JSON-LD (Vorgabe 16.11.: keine Schlagworte in der Anzeige).
- Gestaltung: dunkle Fläche und Farbtoken wie die App (HUD), inline, ohne Skript, ohne externe Ressourcen.
- Kopf `Cache-Control: public, max-age=3600`.
- Sicherheit: alle Texte HTML-maskiert; im JSON-LD werden `<`, `>` und `&` als `<` usw. geschrieben, damit kein Text das `<script>` beenden kann. Die Kennung wird vor jeder Suche gegen das Muster der Kennungen geprüft (`^[a-z0-9][a-z0-9._-]{0,127}$`).

### 4.3 Zuordnung STAC → schema.org

Eine reine Funktion im Modul `catalog` (`catalog/schema_org.py`) bildet eine STAC Collection auf ein `Dataset` ab. Sie gilt für volle Einträge (aus `to_stac_collection`) und gelistete (gespeichertes Dokument) gleich, denn beide sind STAC Collections. Felder wie §3.3. Kein Feld wird erfunden: fehlt etwas, fehlt das Feld.

### 4.4 Verteilungen

- **Volle Einträge:** ein `DataDownload` auf die Item-Liste der eigenen STAC-API (`{Basis}/stac/collections/{id}/items`, `encodingFormat` `application/geo+json`); die Items tragen die Links zu den Dateien. Ein zweites `DataDownload` gibt es nicht, weil ein voller Eintrag nicht aus einer Datei besteht.
- **Gelistete Einträge (falls F1 ≠ 1):** der Link „Source“ (`rel: via`) als `contentUrl`, Format aus dem Eintrag, wo vorhanden.

### 4.5 `robots.txt`

```
User-agent: *
Disallow: /stac/
Disallow: /collections/
Disallow: /results/
Disallow: /processing/
Disallow: /coverage
Disallow: /aoi
Disallow: /geocode
Disallow: /catalogue/
Disallow: /colormaps
Sitemap: {Basis}/sitemap.xml
```

Grund: Kachel- und Suchrouten lösen Lesezugriffe auf die Quellen aus; ein Crawler, der Links folgt, würde ihre Last vervielfachen (Abnahme §7 Punkt 10). Erlaubt bleiben `/`, `/datasets/` und die Sitemaps.

### 4.6 Was nie hineinkommt

Prototyp-Einträge (`proto-`, `legal_status` ≠ `cleared`), ausgeschiedene Einträge, und von den gelisteten alles außer `state = 'published'` — insbesondere nie `link_hidden`. Für jeden dieser Fälle ein Test.

### 4.7 Logs

Die neuen Routen schreiben selbst keine Zeile. Das Zugriffsprotokoll schreibt den Pfad `/datasets/{id}` wie heute `/stac/collections/{id}`; die Kennung eines Datensatzes ist öffentlich (sie steht in der Sitemap) und keine AOI. Wenn Otto das anders sieht, ersetzt `loggable_path` die Kennung durch `{datasetID}` wie bei Jobs (Auslegung A6).

### 4.8 Ausgehende Requests

Keine. Volle Einträge kommen aus der Registry im Speicher, gelistete aus Postgres; `gateway` wird nicht berührt.

## 5. Schnitt (höchstens zwei Draft-PRs)

1. **PR 1 — Backend:** dieser Plan, Log-Zeile, `catalog/schema_org.py`, `api/discoverability_route.py` (Seite, Sitemap-Index, Teildateien, `robots.txt`), `EARTHX_PUBLIC_URL` in `docker-compose.yml`, Vite-Weiterleitung, Tests. Umfang nach den Empfehlungen: nur volle Einträge.
2. **PR 2 — Frontend:** `/?dataset={id}` öffnet den Data catalogue mit den Details des Eintrags (F3 = 1), Tests und Browser-Check. Ist F1 = 2 oder 3, kommen die gelisteten Einträge ebenfalls in PR 2 (Teildateien aus Postgres in Schlüsselfolge, je 50 000).

## 6. Tests

- `catalog`: Zuordnung je Feld; Box „S W N E“; offenes Ende `..`; Beschreibung > 5000 Zeichen gekürzt; fehlende Felder fehlen; DOI; Konto-Quelle `isAccessibleForFree: false`; zweckfremd: leere Provider-Liste, Collection ohne Ausdehnung.
- `api`: Seite mit gültigem JSON-LD (aus dem HTML geparst); Maskierung von `</script>` und HTML in Titel und Beschreibung; `404` für unbekannt, `proto-`, ausgeschieden, ungültige Kennung (Großbuchstaben, `..`, überlang); nur `GET`; Sitemap-Index und Teildateien gültig nach dem Sitemap-Schema (XML geparst, Namensraum), Teilung bei kleiner Seitengröße (Test setzt 2 statt 50 000), Teildatei über der letzten `404`; ohne `EARTHX_PUBLIC_URL` `404` für Sitemap und `robots.txt`; ungültige Basisadresse stoppt; keine Logzeile mit Kennung aus den neuen Routen.
- Keine Netzwerkzugriffe (bestehender Test `test_no_outbound_outside_gateway.py` gilt weiter).

## 7. Fragen an Otto

**F1 — Gelistete Einträge (rund 88 000, fremde Metadaten, Lizenz je Eintrag, `link_hidden` nie):**
1. Nur die vollen Einträge bekommen Seite, JSON-LD und Sitemap **(Empfehlung)**: Die Quellen veröffentlichen diese Metadaten selbst; 88 000 Seiten ohne eigenen Inhalt riskieren die Einstufung als massenhaft erzeugte Seiten (§3.5) und können die vollen Einträge mit herunterziehen. Gelistete bleiben über den Data catalogue erreichbar.
2. Volle und alle sichtbaren gelisteten (`published`), gelistete mit `isBasedOn` auf die Seite bei der Quelle; Sitemap-Index mit zwei Teildateien für die gelisteten.
3. Wie 2, aber gelistete ohne Sitemap (Seite und JSON-LD erreichbar, aber nicht angemeldet).

**F2 — Weiterführen in die App:**
1. Keine automatische Weiterleitung; die Seite ist kanonisch und hat einen sichtbaren Link „Open in EarthX“ **(Empfehlung, §3.2)**.
2. Sofortiger Meta-Refresh auf die App (Google wertet das als Weiterleitung, das JSON-LD der Seite zählt dann nicht).
3. Weiterleitung per JavaScript nur im Browser (Crawler ohne JavaScript bleiben auf der Seite; Risiko Cloaking).

**F3 — Ziel des Links „Open in EarthX“:**
1. `/?dataset={id}` öffnet die App mit dem Data catalogue und den Details dieses Eintrags (Frontend in PR 2) **(Empfehlung)**.
2. Nur die Startseite `/`.

## 7a. Antworten Otto (29.11.2026)

F1 = 1, F2 = 1, F3 = 1, wie gebaut ([#459](https://github.com/oscipal/earthX/pull/459), [#460](https://github.com/oscipal/earthX/pull/460)). Gelistete Einträge bekommen damit weder Seite noch JSON-LD noch einen Platz in der Sitemap; Folge siehe §9. Die Quellen in §3.6 müssen nicht nachbelegt werden (Otto, 29.11.2026).

## 8. Auslegungen (gelten, bis Otto widerspricht)

- **A1:** Adressen wie §4.1; die Seite heißt `/datasets/{id}` und liegt in `api`, nicht im Frontend-Build.
- **A2:** Basisadresse aus `EARTHX_PUBLIC_URL`, nie aus dem `Host`-Kopf; ohne sie keine Sitemap.
- **A3:** `/sitemap.xml` ist immer ein Index, auch mit einer Teildatei; Google nimmt Indizes mit einem Eintrag an.
- **A4:** Verteilung voller Einträge = Item-Liste der eigenen STAC-API (§4.4).
- **A5:** kein `lastmod`, kein `priority`, kein `changefreq` (§3.4).
- **A6:** Kennung eines Datensatzes im Pfad des Zugriffsprotokolls bleibt wie bei `/stac/collections/{id}` (§4.7).
- **A7:** `robots.txt` sperrt die Schnittstellen (§4.5).
- **Für M6:** der vorgeschaltete Proxy gibt `/datasets/`, `/sitemap.xml`, `/sitemaps/` und `/robots.txt` an `api`; `EARTHX_PUBLIC_URL` wird gesetzt; Anmeldung der Sitemap in der Search Console macht Otto.

## 9. Folge

- **Gelistete Einträge mit eigenem Kartenbild (Otto, 29.11.2026, zu F1):** Mit dem Weg „Anzeige“ aus `adr/0039` prüfen, ob Einträge mit eigenem Kartenbild in JSON-LD und Sitemap kommen. Bis dahin bleiben alle gelisteten Einträge draußen.

