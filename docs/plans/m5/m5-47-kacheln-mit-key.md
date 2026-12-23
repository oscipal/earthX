# M5-47 — Kacheln mit Key und erster CDSE-Datensatz (Sentinel-1 GRD): Plan

**Stand:** 20.12.2026, **Fassung 3: H1–H18 = 1 mit Ergänzungen (Otto, 20.12.2026, §9a), Messpunkte S1–S6 (§4.1); PR 1 gebaut (§6.5), Messblock §4.2; Fassung 4: H19 = 1, Live-Smoke = 1, Suche unter Last (§3.10); H20 = 1; H11 = 1 (21.12.2026); Fassung 5: Messblock Lauf 2 (§9.1), Nachfüllen des Kopfs (§3.6), H21 = 1 (21.12.2026); Fassung 6: Messblock Lauf 3 (§9.2), Filter als CQL2 JSON; Fassung 7: H22–H24 = 1 mit Änderungen, H25 = 3, Bestätigung von Keys (§3.11, PR 2); H26 = 1, H27 = 1, Ausbreitung (22.12.2026); Fassung 8: Messblock Lauf 4 (§9.3), G1-Ausweg entfällt, Beleg TPS bei jedem Zoom (H28); Fassung 9: H28 = 1 (gebaut in PR 1), H30 = 1 und H31 = 1 mit Ergänzungen (22.12.2026); Onboarding-Check bei Key-Pflicht (§9a); Fassung 10: PR 1 gemergt, drei CI-Korrekturen angenommen, Auflage Stack-Probe, PR 2 begonnen (23.12.2026); Fassung 11: PR 2 gebaut (§6.6), Gesamtprobe K1–K9 (§4.3)**, Plan und PR 1 in [#599](https://github.com/oscipal/earthX/pull/599), PR 2 in [#608](https://github.com/oscipal/earthX/pull/608).
**Aufgabe:** M5-47 aus `adr/0034` §10 (Zeile M5-47); Auftrag Otto 20.12.2026, **Stufe B**, höchstens zwei Bau-PRs, der
zweite auf einem zweiten `claude/`-Branch. Dieser Plan-PR zählt nicht. Gebaut wird erst nach Ottos Antworten.

**Grundlage (Rang beachten):** `adr/0034` §5.3, §5.4 (mit den Nachträgen vom 19.12. und 20.12.), §5.5, §6.3 (mit
Nachtrag), §7.1 (C1a), §7.2, §7.3, §7.4, §8, §9 (T2, T7, T8, T13), §10 (Zeile M5-47), §13 (F6, F7), §14; `adr/0032` §6
(Szenen bei jedem Zoom, Budget je Kachel), §9 (`min_zoom`, `overview`); `adr/0018` F1 (TPS über die GCPs);
`adr/0040` §5, §7 (Dialekte); `docs/plans/m5/m5-44-registry-schloss.md` (R2, R4); `docs/plans/m5/m5-45-keys-am-konto.md`
(§9b, S29); `docs/plans/m5/m5-46-gateway-nachweis.md` (§3.3 Opener, §4 Prüfweg `s3_range`, §4.2 Wertung, G4, G5, G9,
§10.3, §10.4 mit Ottos Entscheidung vom 20.12.); `KLAERUNGEN` B8 (Nachtrag M5-46), B9, B11; `docs/lokale-pruefung.md`.

**Ottos Messungen vom 19.12.2026 (CDSE, eigenes Konto, lokal), aus dem Auftrag:**

- Endpunkt `eodata.dataspace.copernicus.eu`, Bucket `eodata`, Region `default`, Pfad-Stil.
- Ordner `Sentinel-1/SAR/IW_GRDH_1S-COG/<Jahr>/<Monat>/<Tag>/<Produkt>_COG.SAFE/` mit `annotation/` (auch
  `calibration/`, Noise, RFI, Namen mit `-cog`), `manifest.safe` und `measurement/*-cog.tiff`; rund 950 Produkte je Tag;
  alles entpackt.
- GRD-COG je Polarisation: 25145 × 23673 UInt16, Blöcke 1024 × 1024, ZSTD, NoData 0, 6 Übersichten bis 392 × 369, rund
  0,5–0,8 GB. Das rohe GRD (`IW_GRDH_1S`) hat Zeilenblöcke ohne Übersichten. Alle nur über GCPs verortet.
- Bereichsanfragen liefern `206`.

**Grenzen:** Modulgrenzen nach `architekturplan.md` 3.1; die einzige Importkante, über die dieser Plan spricht, ist
keine neue (`api → identity`, `api → readers` gibt es). Keine Anfrage an eine echte Quelle aus der Sitzung
(`adr/0002`). Keine Secrets, Keys, Adressen, Konto- oder Item-IDs, Pfade von Produkten im Repo oder PR; öffentliche
Hostnamen der Quelle in der Registry wie bei anderen Quellen (Ausnahme Prüfobjekt: H4). Ausgehend nur über `gateway`.
Nichts unter `.github/` (§8.4).

**Belegstufen:** **P** im Repo gelesen (Stand `main` 66029ab), **P\*** Doku über einen Hilfsagenten gelesen (Quelltext
der CDSE-Doku auf GitHub, Branch `publish`; Meldungen auf `dataspace.copernicus.eu/node/…`), **S** Suchtreffer
(Forum, Wortlaut nicht geprüft), **A** eigene Ableitung. Gemessen wurde in dieser Sitzung nichts.

---

## 0. Kurzfassung

1. **Datensatz (§3.1, H1, H5):** neuer Eintrag `sentinel-1-grd-cdse` neben dem anonymen `sentinel-1-grd` aus Earth
   Search, kein Ersatz unter `min_zoom`: Die Dateien haben 6 innere Übersichten, also gilt F7 (Übersichten der Szene bei
   jedem Zoom, `min_zoom` 0, `overview: scenes`). Lizenz wie beim anonymen Eintrag, `results_shareable: true`.
2. **Katalog (§3.2, H2, H3):** Items aus dem STAC von CDSE (Collection `sentinel-1-grd`, nur COG-Produkte [P\*, S]) über
   einen neuen handgeschriebenen Dialekt, föderiert wie Earth Search. Asset-Keys, hrefs, Paging, Filter und
   Aggregation sind nicht dokumentiert: **Messpunkte S1–S6 für Otto** vor PR 1 (§4.1).
3. **Registry (§3.3, H4):** Zeile `cdse` in `providers.yaml`, `credential: cdse` für den Key-Host in `hosts.yaml`, eine
   Zeile ohne `credential` für den Katalog-Host. Prüfobjekt: das `manifest.safe` eines festen frühen COG-Produkts, von
   Otto gewählt.
4. **Kacheln mit Key (§3.4, H6, H12–H14):** über `api` unter dem Präfix `/keyed/`, weil nur `api` S29, Sitzung und
   `identity` hat; der `tiler` bleibt ohne Secret und antwortet für Einträge mit `W3` immer `403` mit
   `X-EarthX-Locked`. Die Prüfung „gültiger Key dieses Anbieters“ steht vor jedem Cache; jede Antwort
   `private, no-store`; ohne Key `403` mit `X-EarthX-Locked: cdse`.
5. **Lesen (§3.5, H9):** Opener aus M5-46, darüber ein `WarpedVRT` mit TPS durch die GCPs wie heute bei Sentinel-1
   (`adr/0018` F1), Übersichten der Szene bei jedem Zoom.
6. **Kopfcache (§3.6, H8):** im Prozess hinter der Key-Prüfung, Schlüssel Datei plus ETag, 5 min, nur der Kopf; jede
   spätere Bereichsanfrage trägt `If-Match`, ein `412` verwirft den Eintrag.
7. **Grenze je Key (§3.7, H7):** feste Teilung von `connections_per_key` über alle Prozesse, die mit Key lesen, gezählt
   je Konto und Anbieter, nie aus dem Key.
8. **Ablehnung bei einer Kachel (§3.8, H10, H11):** `InvalidAccessKeyId`/`SignatureDoesNotMatch` an einer Kachel startet
   die Prüfung nach §6.3 (mit der Sperre aus G5): ungültig löscht, nicht erreichbar behält. Abgelaufen hängt an Ottos
   Messung.
9. **Messung (§4, H15):** Messwerkzeug und Block mit PR 1: Opener (ohne und mit Kopfcache) gegen `/vsicurl/` je
   Kachel, TPS-Kosten, `If-Match`, M4 (Weiterleitungen, 5. Verbindung). Ergebnis in diesen Plan, bevor über einen
   Ausweg entschieden wird.
10. **Oberfläche (§3.9, H16):** „Add“ für Einträge mit `W3`, Kacheln nur mit gültigem Key, Schloss in der Layer-Zeile
    wie im Data catalogue. Nichts von UI-14.
11. **Schnitt (§6, H17):** PR 1 Registry, Katalog, Lesen, Kopfcache, Grenze je Key, Sperre im `tiler`, Messblock; PR 2
    Kacheln in `api`, Proxy, Oberfläche, Gesamtprobe. Keine neue Abhängigkeit, nichts unter `.github/`.

---

## 1. Befund am Code [P]

| Thema | heute | Folge für M5-47 |
|---|---|---|
| `sentinel-1-grd.yaml` | Earth Search, `georeferencing: gcp_tps`, `min_zoom` 0, `overview: scenes`, Lizenz Sentinel Data Legal Notice, Stufe `processing`, `account: none` | Vorlage für den neuen Eintrag (§3.1) |
| `providers.yaml` | `providers: {}`; Felder seit M5-46: `s3_range`, `s3_region`, `check_object`, `path_checked_at` (Pflicht über `catalog`) | erste echte Zeile (§3.3) |
| `DatasetRegistry` (`registry.py`) | prüft `W3` ↔ Anbieter ↔ Key-Hosts ↔ `credential`; Asset-Hosts nur Key-Hosts, Katalog-Host nie | greift mit dem Eintrag zum ersten Mal an echten Zeilen |
| Raster-Routen (`api/tiler.py`, `api/area_statistics.py`, Zuschnitt, Punktwert) | **kein** Blick auf `W3`; ein Eintrag mit `W3` liefe über `/vsicurl/` ohne Key an den Key-Host | Sperre vor jedem Lesen, schon in PR 1 (§3.4) |
| `readers/keyed.py` | Opener über `gateway`, ein Fenster je Datei, kein Cache, Fehler nur als `KeyedReadFailed(kind)`; ein Datensatz wird im Faden gelesen, der ihn öffnet | Grundlage (§3.5); Kopfcache (§3.6) |
| `readers/cog.py` | `AssetPath` ist ein `/vsicurl/`-Pfad; GCP-Dateien als `WarpedVRT` mit `SRC_METHOD=GCP_TPS` | neuer Typ für ein Asset mit Key (§3.5) |
| `access` | reicht keinen `Credential` durch (M5-46 G9 = 1: kommt mit M5-47) | Parameter `credential` in `access.tiles`, `access.mosaic_tiles` |
| `readers/limits.py` | Plätze je Host (M5-36), geteilt durch `EARTHX_SOURCE_INSTANCES` (Produktion: 2, `api` und `tiler`) | Vorbild für die Grenze je Key (§3.7) |
| Sitzung und Keys | nur `api` hat S29 (`compose.prod.yaml`, Secret `identity-user-keys`), `identity-pgpass` und die Sitzung (`identity/sessions.py`, 60 s im Prozess) | H6 |
| `Keys` (`identity/keys.py`) | `put`, `statuses`, `_recheck` mit Sperre `check_tried_at` (Migration 060), Löschen bei `invalid` mit Audit | Prüfung nach einer Ablehnung an der Kachel (§3.8) |
| Statistik-Cache | `PostgresStatsCache` je Datensatz, Item, Asset | für Daten mit Key nicht dauerhaft (C1a, H14) |
| Adapter | `stac_api` mit Dialekten `earth-search-v1` und `fsdi-stac-v1`; der allgemeine Dialekt aus `adr/0040` ist nicht gebaut (S1–S4 nach M5) | neuer Dialekt für CDSE (H2) |
| Proxy (`deploy/proxy/Caddyfile`) | `/collections/*`, `/results/*` … an den `tiler`, der Rest an `api`; CSP `connect-src` ohne CDSE | Route `/keyed/*` an `api` (H6); CSP bleibt, der Browser spricht CDSE nie |
| Frontend | Schloss und Formular mit Speichern und Status (M5-44, M5-45, M5-46); bei `W3` „Source“ statt „Add“ (R2 = 1, bis M5-47) | §3.9 |

## 2. Was die Doku von CDSE sagt [P\*, S]

Gelesen von einem Hilfsagenten am 20.12.2026, nur Doku (Quellen §10); kein API- oder Datenhost.

- **STAC:** `https://stac.dataspace.copernicus.eu/v1/`, Collection `sentinel-1-grd` [P\*]. Sie enthält nach einem
  Forenbeitrag nur die COG-Produkte; die Item-IDs enden auf `_COG` [S]. Asset-Keys, die Form der hrefs (`s3://eodata/…`
  oder `https://…`), ob die Suche ohne Token geht und Grenzen der API nennt die Doku **nicht**; ein Forenbeitrag nennt
  5 Anfragen je Sekunde, darüber `429` [S]. Der alte Endpunkt `catalogue.dataspace.copernicus.eu/stac` war zur
  Abschaltung ab 17.11.2025 angekündigt [P\*].
- **OData:** Filter `productType eq 'IW_GRDH_1S-COG'` dokumentiert [P\*]; anonyme Suche nicht geklärt.
- **Das Produkt:** „SAFE with COG“ seit 06.06.2023; Metadaten, Format und Werte wie das Original, nur `measurement/` als
  COG (ZSTD verlustfrei, NoData 0, 6 Übersichten, Blöcke 1024, kein BigTIFF); Produktname mit `_COG` und neuer CRC; das
  Archiv wurde bis 2014 zurück umgesetzt [P\*, Vollzug S]. Passt zu Ottos Messung. Eine eigene Lizenzaussage zur COG-Fassung
  fehlt; die Sentinel-Daten stehen unter der Legal Notice [P\*, S].
- **S3:** Kontingente je Konto 4 Verbindungen, 20 MB/s je Verbindung, 12 TB in 30 Tagen, 2000 Anfragen je Minute [P\*].
  Was ab der 5. Verbindung geschieht, ist nicht dokumentiert. Keine HTTP-Weiterleitungen dokumentiert, nur DNS-Verteilung
  auf zwei Betreiber [P\*]. Seit 17.09.2025 keine doppelten Schrägstriche in Pfaden [P\*].
- **Abgelaufener Key:** kein Code in der Doku; Forenbeiträge nennen `InvalidAccessKeyId` bzw. „403 forbidden“, auch bei
  Störungen auf Seiten von CDSE [S]. Darum bleibt Ottos eigene Messung maßgeblich (H11).
- **Prüfobjekt:** Die Doku nennt kein kleines, stabiles Objekt für jedes Konto [P\*].

---

## 3. Entwurf

### 3.1 Datensatz (H1, H5)

- **ID und Titel:** `sentinel-1-grd-cdse`, „Sentinel-1 GRD (CDSE)“. Der anonyme Eintrag bleibt unverändert.
- **Gleich wie beim anonymen Eintrag** (je Feld mit Herkunft im Kommentar, B10): `format: cog`,
  `georeferencing: gcp_tps`, `line_times`, Fähigkeiten, `default_render` (VV oder HH, dieselbe Streckung, weil dieselben
  DN; zu prüfen im Messblock an zwei Szenen), `band_units`, `sar_quantity`, `notices`, `limitations` (ohne den Satz zum
  Bucket-Betreiber, dafür „converted to cloud-optimized GeoTIFF by the provider, values unchanged“), `search_filters` nur
  so weit S3 sie trägt.
- **Viewer:** `min_zoom` 0, `overview: scenes`, `overview_substitute: null` (F7: innere Übersichten vorhanden), `max_zoom`
  19, `group_by` wie beim anonymen Eintrag.
- **Zugang:** `account: free_account`, `account_provider: cdse`, `account_paths: [W3]`, `token_free_checked_at: null`,
  `method` „S3 with the user's own key, signed per request through gateway“, `cors: false`.
- **Quelle:** `adapter` nach H2, `asset_hosts: [eodata.dataspace.copernicus.eu]`, `asset_href_rewrites` von der Form der
  hrefs auf `https://eodata.dataspace.copernicus.eu/eodata/` (Pfad-Stil; nach S2), `item_holding: federated`.
- **Hilfs-Assets** (Annotation, Kalibrierung, Noise, Manifest) nach S2 in `auxiliary_assets`; gelesen werden sie in
  M5-47 nicht, sie sind der Grund für CDSE (M5-31, M5-48).
- **Lizenz (H5):** Block wie `sentinel-1-grd` (Legal Notice, Stufe `processing`), Attribution gleich. `results_shareable:
  true` in `providers.yaml`. Jobs mit Key kommen mit M5-48: Bis dahin lehnt `api` einen Auftrag auf einem Eintrag mit
  `W3` mit `409` „Processing with a key comes later“ ab, und das Processing-Panel zeigt ihn gesperrt (§3.9).

### 3.2 Katalog (H2, H3)

- **Empfehlung:** neuer Dialekt `cdse-stac-v1` in `adapters/stac_api.py` (wie `fsdi-stac-v1`: Art, Seitenmarke,
  Filterfähigkeit, Schreibweise, Normalisierung), föderiert, anonym, Katalog-Host `stac.dataspace.copernicus.eu` mit
  eigener Zeile in `hosts.yaml` ohne `credential` (`adr/0034` §8.1: der Katalog ist kein Key-Host). Grenze nach S5:
  vorläufig 2 Verbindungen und 0,25 s Abstand (unter den 5 je Sekunde aus dem Forum [S]).
- Die Werte des Dialekts kommen aus Ottos Messpunkten S1–S6 (§4.1), nicht aus der Doku, die sie nicht nennt.
- **Coverage (H3):** Kann der STAC von CDSE aggregieren (S4), wie Earth Search über `upstream-aggregation`. Sonst gibt es
  keinen Weg ohne Materialisieren, und Materialisieren scheidet aus (rund 950 Produkte am Tag seit 2014, weit über der
  Grenze von 250 000 Items aus `adr/0040` P4 [A]); dann H3 Option 2.

### 3.3 Registry: `providers.yaml`, `hosts.yaml`, Prüfobjekt (H4)

```yaml
providers:
  cdse:
    title: Copernicus Data Space Ecosystem
    credential: s3
    fields: [access_key_id, secret_access_key, expires_on]
    check: s3_range
    s3_region: default                       # Ottos Messung 19.12.2026
    check_object: eodata/<nach H4>
    key_hosts: [eodata.dataspace.copernicus.eu]
    connections_per_key: 4                   # Quotas der CDSE-Doku, 4 Verbindungen je Konto
    create_key_url: <öffentliche Seite des S3-Keys-Managers in der CDSE-Doku>
    terms_url: <Bedingungen von CDSE>
    results_shareable: true                  # H5, setzt Otto
    path_checked_at: <Tag des grünen Laufs gegen den Fixture-Server in PR 1>
```

- `hosts.yaml`: `eodata.dataspace.copernicus.eu` mit `credential: cdse`, `connections: 4` und `reason` (Kontingent je
  Konto; die Grenze je Key ist enger, §3.7); `stac.dataspace.copernicus.eu` nach §3.2.
- **Prüfobjekt (H4):** klein (nur ein Byte wird gelesen, die Größe zählt also kaum), für jedes Konto lesbar, langfristig
  stabil. Vorschlag: das `manifest.safe` eines frühen IW-GRD-COG-Produkts (Archiv bis 2014 umgesetzt [S]); ein Produkt
  von 2015 wird weder neu erzeugt noch verschoben, solange CDSE das Archiv hält [A]. Otto wählt es lokal und prüft: `206`
  mit einem frischen Key, `InvalidAccessKeyId` mit einem unbekannten. Die Doku nennt kein besseres Objekt (§2).
- Der Pfad ist öffentlich (Produktnamen sind öffentlich) und berührt keinen Nutzer, aber er ist eine Item-ID im Repo.
  Darum H4.

### 3.4 Kacheln mit Key (H6, H12, H13, H14)

**Wo (Empfehlung H6 = 1):** `api` bekommt dieselben Kachelrouten wie der `tiler` unter `/keyed/collections/…` (Szene,
Mosaik, Übersicht, TileJSON, Statistik je Szene, Punktwert; nach H13), gebaut aus derselben Fabrik in `api/tiler.py`, aber
nur für Einträge mit `W3`. Der Proxy leitet `/keyed/*` an `api`. Gründe [A]:

- S29, Sitzung und `identity` liegen schon nur in `api`; der `tiler` bliebe ohne Secret (`architekturplan.md` 11 gilt
  dort weiter) und ohne Zugang zum Schema `identity`. Mit H6 = 2 hielten zwei Dienste S29 (T13 doppelt).
- `api` liest schon Raster (`area_statistics.py`, `listed_raster_route.py`); neu ist nur die Menge.
- Preis: Kacheln mit Key teilen CPU und Speicher mit der Suche (`api`: 4 CPU, 4 GB, davon 0,7 GB Modell). Für die
  ersten Nutzer mit Key reicht das [A]; getrennte Pools sind die Maßnahme aus `adr/0034` §9 T2 für M6.

**Ablauf je Anfrage unter `/keyed/`** (Reihenfolge fest, Test je Schritt):

1. Eintrag hat `W3`, sonst `404`.
2. Sitzung aus dem Cookie (wie `/keys`); ohne Sitzung `403` mit `X-EarthX-Locked: cdse`.
3. **Key-Prüfung vor jedem Cache:** Zeile des Kontos für den Anbieter mit Status `valid`, nicht abgelaufen; sonst `403`
   mit `X-EarthX-Locked: cdse`. Geöffnet mit S29 zu einem `Credential`; der geöffnete Key lebt höchstens 60 s im Speicher
   des Prozesses (`adr/0034` §5.3, H12), geleert bei `PUT`, `DELETE`, Löschen nach Ablehnung und Löschen des Kontos in
   diesem Prozess. Erst danach Item-Cache, Kopfcache, Statistik.
4. Zoom, Budget je Kachel, Operatoren wie im `tiler`.
5. Lesen über §3.5 mit dem `Credential`, gezählt nach §3.7.
6. Jede Antwort, auch Fehler: `Cache-Control: private, no-store` (wie `adr/0024` R7), `Vary: Cookie`.

**Im `tiler` (schon PR 1):** Jede Raster-Route (Kachel, TileJSON, Statistik, Zuschnitt, Punktwert, Übersicht) antwortet
für einen Eintrag mit `W3` vor jedem Lesen `403` mit `X-EarthX-Locked: cdse` und `no-store`. Dieselbe Sperre in den
Raster-Routen von `api` außerhalb `/keyed/`, die Einträge der Registry lesen (Flächenstatistik). So läuft nie ein Lesevorgang ohne Key an den
Key-Host, auch nicht zwischen PR 1 und PR 2.

**Was nicht dauerhaft gespeichert wird (C1a, H14):** Statistik je Szene und Fläche für Einträge mit `W3` nicht in
Postgres, nur flüchtig im Prozess hinter Schritt 3 (eine LRU wie der Kopfcache, 5 min). Item-Cache und Auswahl-IDs
bleiben, wie sie sind: Metadaten, anonym gelesen (`adr/0034` §7.2).

**Umfang (H13):** Kachel, TileJSON, Statistik je Szene (der Stretch des Viewers braucht sie) und Punktwert. Zuschnitt,
Download, Jobs und Ergebnis-Links mit Key kommen mit M5-48; bis dahin `409` mit eigenem Text, das Frontend sperrt die
Knöpfe mit Tooltip.

### 3.5 Lesen: Opener, TPS, Übersichten (H9)

- Neuer Typ `KeyedAsset` in `readers` (URL nach `check_url`, Datensatz, Item, Asset, `georeferencing`, Anbieter); kein
  `/vsicurl/`-Pfad. `access.open_asset` und `access.open_mosaic` nehmen ihn mit einem `Credential` (G9 = 1).
- `CogReader` öffnet ihn über `keyed_dataset` und legt den `WarpedVRT` mit `SRC_METHOD=GCP_TPS` darüber wie heute
  (H9 = 1). Damit liegen beide Sentinel-1-Einträge an denselben Stellen der Karte.
- **Ein Faden je Datensatz** (M5-46 §10.3): Eine Kachel öffnet, liest und schließt im selben Faden des Pools; das Mosaik
  öffnet jede Szene in dem Faden, der sie liest (heute `uncounted` + `read_slots`, dasselbe Muster).
- **Übersichten:** GDAL wählt die Stufe selbst; bei z0–z6 liest eine Kachel einen Block der gröbsten Übersicht (392 × 369,
  ein Block), darüber 1–4 Blöcke der passenden Stufe [A]. Blöcke von 1024 × 1024 UInt16 sind roh 2 MB; mit ZSTD auf
  Radar-Rauschen grob 1–1,5 MB [A, Messblock]. Bei 20 MB/s je Verbindung sind das 50–75 ms je Block, eine Kachel über
  vier Blöcke mit 4 Verbindungen also rund 0,1–0,3 s plus Umlaufzeiten [A]. Das Budget je Kachel (4 s, `adr/0032` §6.2)
  bleibt.
- **TPS-Kosten:** heute bei Sentinel-1 rund 0,1–0,3 s je Kachel von z7 bis z13 (DS-04 §11 [M]). Neu misst der Block den
  Bau des `WarpedVRT` je Öffnen und die Abweichung eines GCP-Polynoms zum TPS (für H9 Option 2).

### 3.6 Kopfcache (H8)

- **Was:** je Datei der Kopf: die Bytes von 0 bis vor den ersten Datenblock (aus den kleinsten `TileOffsets`, die GDAL
  liest; höchstens 512 KiB), dazu Größe und ETag. Nichts von Datenblöcken (Ottos Entscheidung vom 20.12.: nur der Kopf).
- **Schlüssel:** URL nach `check_url`; der Eintrag trägt den ETag. Nichts aus Key, Konto oder Sitzung.
- **Gefüllt** nur aus einem `206` mit `ETag` und passendem `Content-Range`, in einem Lesevorgang, der Schritt 3 aus §3.4
  bestanden hat. **Gelesen** nur hinter Schritt 3, also nur für Konten mit gültigem Key desselben Anbieters (C1a, F6).
- **ETag sichern:** Nach einem Treffer trägt jede Bereichsanfrage dieser Öffnung `If-Match: <ETag>`. `412` heißt: Datei
  geändert; der Eintrag fällt weg, das Öffnen beginnt einmal neu. Ob CDSE `If-Match` mit `Range` achtet, misst der Block;
  wenn nicht, gilt H8 Option 2.
- **Lebensdauer 5 min, gesamt 64 MB**, LRU, je Prozess; kein Teilen über Prozesse, nichts auf Platte.
- **Nachfüllen (Lauf 2, 21.12.2026):** GDAL liest einen Kopf, der länger ist als die erste Anfrage (16 KiB), dort, wohin
  die IFDs zeigen, also mit Lücken; lückenlos von 0 an lagen nur die ersten 16 KiB, und es wurde nie etwas gespeichert.
  Nach dem Öffnen holt `_Fetch.fill` die fehlenden Bytes nach: `header_layout` sagt, bis wohin das nächste fehlende Stück
  reicht, jede Anfrage holt mindestens doppelt so viel wie vorhanden, höchstens bis 512 KiB, höchstens 4 Anfragen, jede
  mit `If-Match` des ersten ETags. Scheitert sie, bleibt der Cache leer und die Kachel wird trotzdem gelesen. Die
  Zusatzanfragen fallen je Datei höchstens einmal in 5 min an (Tests in `test_keyed_reader.py::TestTheHeadCache`).
- **Kontingent:** Ein Treffer verbraucht nichts beim Anbieter; jede Lücke liest mit dem Key des Fragenden (`adr/0034`
  §7.3, T7). Test mit zwei Fangwert-Keys: der zweite Nutzer bekommt den Kopf aus dem Cache, jede Bereichsanfrage trägt
  seine eigene Signatur.

### 3.7 Grenze je Key über alle Instanzen (H7)

- **Gezählt** wird je (Konto, Anbieter): eine Zahl gleichzeitiger Anfragen an Key-Hosts, nie aus dem Key abgeleitet
  (`adr/0034` §5.5). Jede Bereichsanfrage des Openers wartet auf einen Platz (wartet, lehnt nicht ab, M5-36 §5.3); die
  Wartezeit zählt ins Budget der Kachel.
- **Über alle Instanzen (H7 = 1):** feste Teilung wie M5-36. Je Prozess `floor(Anteil / EARTHX_KEYED_INSTANCES)`, neue
  Variable mit Vorgabe 1 (Zahl der `api`-Prozesse, die Kacheln mit Key liefern). `Anteil` ist bis M5-48 das ganze
  `connections_per_key`, ab M5-48 nach der Teilung Kacheln/Jobs, die M5-48 festlegt (`adr/0034` §7.3: Vorschlag 2/2).
  Ergibt die Teilung 0, startet `api` nicht (Startfehler mit Namen der Variablen). So bleibt die Summe aller Prozesse
  ≤ 4.
- Was CDSE als „Verbindung“ zählt (offene TCP-Verbindungen oder laufende Anfragen), misst der Block (M4). Zählt CDSE
  offene Verbindungen, begrenzt `gateway` dazu den Pool je Host für Anfragen mit Signatur auf dieselbe Zahl.

### 3.8 Ablehnung an einer Kachel (H10, H11)

- Ein Lesevorgang endet mit `KeyedReadFailed("credential_rejected")` (`InvalidAccessKeyId`, `SignatureDoesNotMatch`).
- `api` ruft dann die Prüfung nach `adr/0034` §6.3 für diesen Key (`Keys` bekommt `recheck(account, provider)`, derselbe
  Weg wie `GET /keys` mit Sperre `check_tried_at`, G5): Bei 20 gleichzeitigen Kacheln prüft nur eine, die anderen warten
  auf deren Ergebnis im Prozess bzw. sehen die Sperre.
  - **ungültig:** Zeile gelöscht, Audit `key_rejected`, geöffneter Key aus dem Speicher; die Kachel antwortet `403` mit
    `X-EarthX-Locked: cdse`.
  - **gültig** (die Kachel scheiterte aus anderem Grund) oder **nicht erreichbar:** Key bleibt; die Kachel antwortet `502`
    „the source refused the read“ ohne Auszug.
- **Abgelaufen (H11 = 1, Ottos Messung 21.12.2026):** Ein abgelaufener Key liefert `SignatureDoesNotMatch` wie ein
  gelöschter. Er gilt damit als ungültig: Zeile löschen, Audit `key_rejected`; ein eigenes Audit `key_expired` gibt es
  nicht. Liegt ein angegebenes `expires_on` in der Vergangenheit, darf die Oberfläche „expired“ statt „rejected“ sagen
  (PR 2, §3.9).
- `429` und `5xx` sind keine Ablehnung des Keys (Fehlerarten aus `readers/failures.py`, Unterbrecher je Host).
- **Abgelöst durch H24 (Otto, 21.12.2026), gebaut mit PR 2:** Die Ablehnung an einer Kachel folgt §3.11. Eine einzelne
  `403` wird einmal über eine neue Verbindung wiederholt; danach startet die Prüfung nach H23. Bleibt es ein Fehler,
  antwortet die Kachel `502`, und der Key wird nicht gesperrt. `403` mit `X-EarthX-Locked` gibt es nur noch, wenn
  die Prüfung den Key gelöscht hat oder keiner gespeichert ist.

### 3.9 Oberfläche (H16)

Nur das Nötige, UI-14 bleibt außen vor:

- Data catalogue: bei `W3` „Add“ statt „Source“ (R2 = 1 galt bis M5-47); Schloss wie bisher.
- Karte: Eine Ebene eines Eintrags mit `W3` zeigt Coverage und Footprints immer; Kacheln fordert das Frontend nur an,
  wenn `/keys` den Anbieter als `valid` meldet, und dann unter `/keyed/` (Basis aus `earthx:access`, keine Änderung der
  Kachel-URL sonst).
- Layer-Zeile: dasselbe Schloss wie im Data catalogue (zu oder offen, Tooltip wie dort).
- Antwortet eine Kachel `403` mit `X-EarthX-Locked`, holt das Frontend `/keys` einmal neu; die Schlösser des Anbieters
  gehen gemeinsam zu.
- Processing-Panel, Zuschnitt, Download: für Einträge mit `W3` gesperrt mit Tooltip bis M5-48.

### 3.10 Suche unter Last (Auflage Otto 20.12.2026)

**Verhalten, gebaut in PR 1:**

- **Eine Suche wartet nie auf CDSE.** Der Katalog von CDSE hat in `api` einen eigenen Takt und einen Verbindungsplatz
  je Prozess (`connections: 2` für `api` und `tiler` zusammen, seit 22.12.2026, siehe §9a). Der Takt ist
  `search_interval_s` 1 s mal `EARTHX_SOURCE_INSTANCES` je Prozess (S5).
- **Wie das umgesetzt ist:** Jede föderierte Suche fragt ihre Quelle in `gateway.without_waiting()`; das gilt für die
  Suche allein, die gemischte Suche und die mit Filter in der AOI.
  - Ist bei einem Host mit eigenem Takt der Takt oder der Platz gerade vergeben, sendet `gateway` nichts und bucht
    nichts. Es meldet `HostBusy`, eine Unterklasse von `UpstreamUnreachable`.
  - Hosts ohne eigenen Takt fragt die Suche wie bisher; in `api` hat heute nur der Katalog von CDSE einen.
- **Gemischte Suche:** Sie geht ohne CDSE weiter. `incomplete_collections` nennt `sentinel-1-grd-cdse` mit Grund
  `unreachable`, und das Frontend zeigt den bestehenden Hinweis „Results incomplete: the source was not reachable.“ Wie
  bei jedem Ausfall bleibt CDSE für die Folgeseiten derselben Suche ausgelassen (M3-13 §4.3).
- **Suche nur über CDSE:** `503` mit `Retry-After`, das sind die Sekunden bis zum nächsten Takt, aufgerundet und
  mindestens 1. Der Text nennt keine Quelle.
- **Suchcache:** Eine Seite aus dem Suchcache braucht keinen Takt.
- **Nicht betroffen:** Der Abruf eines Items (`get_item`) und die Gesundheitsprüfung warten weiter auf ihren Takt,
  höchstens einen Takt. Die Pause nach `429` (30 s) bleibt; eine Suche in dieser Zeit endet wie bisher als
  `upstream_error` bzw. `429`.
- **Über alle Instanzen:** Jeder Prozess hat seinen Anteil des Takts. Unter Last lässt ein Prozess CDSE deshalb auch dann
  aus, wenn ein anderer gerade nichts fragt. Das ist die vorsichtige Seite, CDSE bekommt nie mehr als 1 Anfrage je
  Sekunde.

**Tests:**

- `tests/earthx/gateway/test_without_waiting.py` (9):
  - Ist der Takt vergeben, kommt sofort `HostBusy`, ohne dass etwas gesendet oder gebucht wird; der nächste freie Takt
    rückt dadurch nicht nach hinten.
  - Ist der Platz vergeben, gibt es keine Warteschlange.
  - Ein Host ohne Takt verhält sich wie bisher. Außerhalb des Blocks wartet der Takt wie bisher, auch nach einem Fehler
    im Block.
  - Mit Koordinator wird `reserve` mit Wartezeit 0 aufgerufen, und nichts wird gebucht.
- `tests/integration/test_api_federating.py::TestAPacedSourceUnderLoad` (2), mit stehender Uhr:
  - Die zweite gemischte Suche antwortet sofort ohne CDSE, mit `incomplete_collections` `unreachable`; alle anderen
    Quellen werden gefragt.
  - Die zweite Suche nur über CDSE antwortet `503` mit `Retry-After: 1`; die Quelle wird nur einmal gefragt.
  - In beiden Tests wartet kein `sleep`.

**Ergebnisraum (Prüfauftrag):**

- **Suche ohne `collections`:** Sie fragt heute jeden vollen Eintrag in pgstac (`_all_collection_ids`) und sortiert nicht
  nach Fläche oder Zeit aus. Das gilt für alle föderierten Quellen, nicht nur für CDSE.
- **Datensatzwahl:** Nennt eine Suche `collections` ohne `sentinel-1-grd-cdse`, wird CDSE schon heute nie gefragt.
- **Zeitachse und Fläche:** Der Eintrag ist weltweit und reicht vom 03.10.2014 bis heute (offen). Ein Ausschluss nach
  Ausdehnung träfe CDSE nur bei einem Zeitraum ganz vor Oktober 2014 und spart praktisch keine Anfrage.
- **Filter:** Bedingungen, die CDSE nicht anbietet, fallen für CDSE weg (`ignored_filters_by_collection`); gesucht wird
  trotzdem.
- **Fazit:** Wirksam ist nur eine Regel für die Suche ohne Datensatzwahl: H20 = 1 (§9a). Ein Eintrag mit
  `coverage.same_as` wird nur gefragt, wenn die Suche ihn nennt; gebaut in PR 1.

---

### 3.11 Bestätigung von Keys (H22–H24, Otto 21.12.2026; gebaut mit PR 2)

**Annahme (je einmal gemessen, Otto 19.12. und 21.12.2026):** Bei CDSE antwortet ein **unbekannter** Key mit
`InvalidAccessKeyId`, ein **gelöschter oder abgelaufener** mit `SignatureDoesNotMatch`. Ein frischer Key bekommt hinter
dem Load Balancer von CDSE eine Zeit lang gemischt `206` und `InvalidAccessKeyId` (§9.2). Darum gilt
`InvalidAccessKeyId` als „noch nicht oder gerade nicht bekannt“, `SignatureDoesNotMatch` als „abgelehnt“. Damit die
Annahme überprüfbar bleibt, schreibt jedes Audit `key_rejected` den S3-Code, der zur Ablehnung führte
(`InvalidAccessKeyId` oder `SignatureDoesNotMatch`, nichts sonst aus der Antwort).

**Eine Prüfung** besteht aus bis zu 5 Versuchen am Prüfobjekt, jeder über eine neue Verbindung (keine wiederverwendete
Verbindung des Pools; dieselbe Adresse genügt, Ottos Befund: DNS nennt nur eine). Sie endet beim ersten `206` oder beim
ersten `SignatureDoesNotMatch`. Ergebnis:

| Versuche | Ergebnis der Prüfung |
|---|---|
| ein `206` (auch nach `InvalidAccessKeyId`, „gemischt“) | `confirmed` |
| ein `SignatureDoesNotMatch` | `rejected` |
| alle `InvalidAccessKeyId` | `unknown_to_provider` |
| alle `429`, `5xx`, Zeitüberschreitung, `AccessDenied`, `404` usw. | `unavailable` wie bisher (M5-46 §4.2) |
| `InvalidAccessKeyId` und `unavailable` gemischt, ohne `206` | `unknown_to_provider` (H26 = 1); `unavailable` nur, wenn kein Versuch eine Antwort zum Key gab |

**Bei `PUT /keys` (H22 = 1):**

- `confirmed`: speichern, bestätigt, kein Hinweis.
- `rejected`: nicht speichern, `422` „Key rejected by <provider>“, Audit `key_rejected` mit Code.
- `unknown_to_provider`: speichern als **unbestätigt**; Hinweis in der Oberfläche: „Key saved, but the provider has not
  confirmed it yet. New keys can take a while to become active.“
- `unavailable`: nicht speichern, `503` wie bisher.
- Der erste `206` bei normaler Nutzung (Kachel, Statistik, Prüfung) bestätigt einen unbestätigten Key, einmal.

**Bei einem gespeicherten Key (H23 = 1):**

- **Bestätigter Key:** gelöscht erst nach mindestens 3 Prüfungen über mindestens 30 Minuten, deren Ergebnis jedes Mal
  `rejected` war, und zwar mit **allen** Versuchen `SignatureDoesNotMatch`. Ein `206` dazwischen setzt den Zähler zurück.
  Ist ein angegebenes `expires_on` vorbei, wird beim ersten `rejected` sofort gelöscht (H11). `InvalidAccessKeyId`
  allein löscht einen bestätigten Key nie; er gilt dann als „derzeit nicht nutzbar“ (Oberfläche: „<Anbieter> doesn't
  accept this key right now.“, Otto 23.12.2026, §9a).
- **Unbestätigter Key:** gelöscht, wenn er 24 Stunden nach dem Anlegen noch keinen `206` hatte. Geprüft bei der
  nächsten Nutzung oder Prüfung, ohne eigenen Hintergrundjob (`adr/0034` §6.3: keine Prüfung ohne den Nutzer); Audit
  `key_rejected` mit Code `InvalidAccessKeyId`. Was ein `SignatureDoesNotMatch` an einem unbestätigten gespeicherten
  Key bewirkt: sofort löschen wie bei `PUT`, Audit `key_rejected` mit Code (H27 = 1).
- Die Sperre von höchstens einer Prüfung je Key und 10 Minuten bleibt (G5). Drei Prüfungen brauchen damit mindestens
  20 Minuten; die 30 Minuten zählen ab der ersten Ablehnung.

**An einer Kachel (H24 = 1):** Eine `403` mit `InvalidAccessKeyId` oder `SignatureDoesNotMatch` an einer
Bereichsanfrage wird einmal über eine neue Verbindung wiederholt, innerhalb der Grenze je Key. `206` heißt weiterlesen
(und bestätigt einen unbestätigten Key). Sonst startet die Prüfung nach H23. Bleibt es danach ein Fehler, antwortet die
Kachel `502`, und der Key wird nicht gesperrt; das Schloss geht nur zu, wenn die Prüfung ihn gelöscht hat.

**Was PR 2 dafür braucht:**

- `gateway`: eine Anfrage über eine neue Verbindung (ohne Wiederverwendung aus dem Pool), für die Prüfung und die
  Wiederholung an der Kachel; Allowlist, gepinnte Adresse und Logzeile wie bei jeder Anfrage.
- Migration: an `identity.user_key` `confirmed_at`, `rejected_since`, `rejections`; vorhandene Zeilen gelten als
  bestätigt (`confirmed_at = checked_at`, sie hatten beim `PUT` einen `206`). An `identity.audit` die Spalte `code`, nur
  bei `key_rejected`, nur mit den beiden Codes (Prüfung in der Datenbank).
- `readers/key_check.py`: die Prüfung mit Versuchen und dem neuen Ergebnis; `identity/keys.py`: Zustände, Zähler,
  Löschen, Audit mit Code; `api`: Hinweise in `GET /keys` und `PUT /keys`; Oberfläche: die beiden Texte.
- Tests: jede Zeile der Tabelle; gemischt `InvalidAccessKeyId`/`206` bestätigt; `SignatureDoesNotMatch` beim dritten
  Versuch lehnt ab; drei Ablehnungen in weniger als 30 Minuten löschen nicht; `expires_on` vorbei löscht sofort; 24 h
  ohne `206` löschen bei der nächsten Nutzung; der erste `206` an einer Kachel bestätigt; Kachel mit Wiederholung
  `206`; Kachel mit bleibendem Fehler `502` ohne Sperre; Fangwerte in Audit und Log.

## 4. Messung bei Otto

### 4.1 Messpunkte vor PR 1 (von Hand, wie M1–M4)

Die Antworten nennen nur Formen und Zahlen, keine Item-IDs, Pfade oder Keys (PR-Kommentare sind öffentlich).

- **S1 Anonym:** `GET /v1/collections/sentinel-1-grd` und eine Suche `POST /v1/search` mit `collections`, `bbox`,
  `datetime`, ohne Token: Status?
- **S2 Item:** Asset-Keys eines IW-Items; Form der hrefs (Schema und Präfix mit Platzhaltern, z. B.
  `s3://eodata/Sentinel-1/SAR/IW_GRDH_1S-COG/<…>`); Medientypen; Felder für Orbit, relativen Orbit, Modus, Polarisation,
  Datatake, Start und Ende; `proj:*` vorhanden?
- **S3 Suche:** Konformitätsklassen (Filter/CQL2, Query, Sort, Fields); Seitenmarke (Link mit `GET` oder `POST`,
  `token` im Body?); `numberMatched`.
- **S4 Aggregation:** Konformität `aggregation`? Eine Aggregation nach Geohash bzw. Raster möglich?
- **S5 Grenze:** Ab wie vielen Anfragen je Sekunde kommt `429`, mit `Retry-After`?
- **S6 Prüfobjekt (H4):** Größe des gewählten `manifest.safe`; `206` mit frischem Key, Code mit unbekanntem Key.
- **M-abgelaufen (H11):** Code eines abgelaufenen Keys bei `GET` mit `Range: bytes=0-0` (Ottos Messung zu G4).

**Ergebnisse (Otto, 20.12.2026, lokal, anonym bzw. mit eigenem Key):**

- **S1:** `GET /v1/collections/sentinel-1-grd` und `POST /v1/search` ohne Token: beide `200`.
- **S2:** Die Items von `sentinel-1-grd` sind COG-Produkte (ID endet auf `_COG`, `product:type` `IW_GRDH_1S`).
  - Asset-Keys: `vv`, `vh` (bei HH-Produkten `hh`, `hv`), `safe_manifest`, `schema-calibration-<pol>`,
    `schema-noise-<pol>`, `schema-product-<pol>`, `thumbnail`, `Product`.
  - hrefs: `s3://eodata/Sentinel-1/SAR/IW_GRDH_1S-COG/<JJJJ>/<MM>/<TT>/<Id>.SAFE/measurement/<klein>-cog.tiff` bzw.
    `annotation/…-cog.xml`; Medientyp `image/tiff; application=geotiff; profile=cloud-optimized`.
  - Jedes Asset hat dazu `alternate.https` auf den Download-Host von OData (nur OIDC, für uns nicht nutzbar); `Product`
    ist ein ZIP nur mit OIDC; `thumbnail` hat als href `https` auf einen Host von CREODIAS, als Alternative S3.
  - Je Asset: `file:size`, `file:checksum`, `proj:shape` [Zeilen, Spalten], `proj:code` `null` (nur GCPs), `nodata` 0,
    `data_type` `uint16`.
  - Felder: `datetime`, `start_datetime`, `end_datetime`, `platform`, `sat:orbit_state`, `sat:relative_orbit`,
    `sat:absolute_orbit`, `sat:orbit_cycle`, `sar:instrument_mode`, `sar:polarizations`, `sar:pixel_spacing_range`,
    `sar:pixel_spacing_azimuth`, `view:incidence_angle`, `view:azimuth`, `eopf:datatake_id`,
    `product:timeliness_category` (z. B. `NRT-3h`), `processing:version`.
  - `properties._private` mit `product_uuid`: **nicht übernehmen**.
  - Link `rel=enclosure`: `s3://…/<Id>.SAFE/`.
- **S3:** Konformität mit Item Search samt Filter (CQL2 JSON und Text), Query, Sort, Fields; **keine** Aggregation.
  Seiten: Link `rel=next` mit `method: POST` und `body` samt `token` („next:<collection>:<Id>“). Nur `numberReturned`,
  kein `numberMatched`.
- **S4:** keine Aggregation → Coverage nach H3 Option 2 als dokumentierte Ausnahme.
- **S5:** Die 7. Anfrage binnen weniger Sekunden ergab `429` mit `{"error":"WAF","message":"Rate limit exceeded"}`, ohne
  `Retry-After` und ohne Kopfzeilen zur Grenze.
- **S6:** Prüfobjekt `eodata/Sentinel-1/SAR/IW_GRDH_1S-COG/2014/10/03/S1A_IW_GRDH_1SDV_20141003T165234_20141003T165259_002668_002F8B_76FC_COG.SAFE/manifest.safe`:
  22 250 Bytes, `GET bytes=0-0` → `206`, LastModified 2026-01-19, StorageClass `STANDARD_IA`. Unbekannter Key:
  `InvalidAccessKeyId` (aus M1). Der Pfad steht nach H4 (Ausnahme, Otto 20.12.2026) in `providers.yaml`.
- **M-abgelaufen:** gemessen 21.12.2026, `SignatureDoesNotMatch` wie ein gelöschter Key (H11 = 1, §9a).

### 4.2 Messblock mit PR 1

- **Werkzeug:** `backend/earthx/api/measure_keyed.py`, aufgerufen als `python -m earthx.api.measure_keyed` im Image von
  `measure-tiles` (Ziel `app`, wie `measure_tiles`). `tests_live` liegt nicht im Image, deshalb nicht dort (Abweichung
  vom Entwurf). Alle Anfragen über `gateway` mit der Registry des Branches; nur der Vergleichsweg (c) geht über
  `/vsicurl/` mit einer Signatur je Pfad in `GDAL_HTTP_HEADERS` (H15 = 1), GDAL sieht das Secret nie.
- **Key-Datei** außerhalb des Repos, Pfad aus `EARTHX_MEASURE_KEY_FILE`, sonst `%USERPROFILE%\.earthx\cdse-messung.json`.
  Der Block bricht ab, wenn sie fehlt oder im Repo liegt; sie wird nur lesend in den Container gelegt. Inhalt (JSON):
  `access_key_id`, `secret_access_key` und `files`, eine Liste von zwei oder drei `s3://eodata/…/measurement/…-cog.tiff`
  aus der Collection `IW_GRDH_1S-COG`, am besten ein aufsteigender und ein absteigender Überflug an verschiedenen Tagen.
- **Abbruch vor den Schritten:** Die Meldung nennt den Schritt (`user_agent`, `key_file`, `credential`, `registry`,
  `entry`, `policy`, `rewrite`, `gateway`). Ein eigener Fehler behält seinen Text, wenn der garantiert keinen Wert
  enthält: `CannotMeasure` sowie die `ValueError` von `user_agent_from_env` und `Credential`, deren Meldungen fest sind
  und nur Variable oder Feld nennen. Jede andere Ausnahme erscheint nur mit ihrer Art (Fangwert-Tests in
  `test_measure_keyed.py`).
- **Ausgabe:** feste Namen und Zahlen, ein Fehler nur mit seiner Art. Key, Pfade, Hosts, ETags und Item-IDs stehen weder
  in der Ausgabe noch in `messung.json` noch in einer Logzeile (Test `test_measure_keyed.py` mit Fangwerten). Die
  Zeilen von GDAL und `gateway` werden nur gezählt.
- **Schritte:** `check` (Key am Prüfobjekt); `head` (Pixel, GCPs, Übersichten; aus einer Probe der ersten 512 KiB
  Antwort, MB je Datei, ob ein ETag kommt, Lage des Kopfs als festes Wort mit `header_bytes` bzw. `needed_bytes`; dazu
  `head_bytes`, was der Kopfcache nach einem kalten Öffnen hält); `etag` (`If-Match` richtig und falsch: erwartet `206`
  und `412 PreconditionFailed`); `tiles` (je Datei z5, z8, z10, z12, z14 in der Mitte der GCPs, Median aus fünf,
  Anfragen, KiB, ms für (a) `opener_cold` ohne, (b) `opener_head` mit Kopfcache, (c) `vsicurl`; dazu je Weg die erste
  Kachel einer Datei, kalt; eine gescheiterte Kachel zählt in ihrer Zeile unter `failed`, bei GDAL mit dem HTTP-Status
  aus dessen Meldung, die anderen Wege laufen weiter; `statuses` zählt Antworten des Speichers an den Opener außer
  `206`); `tps` (Bau des `WarpedVRT`, Abstand des GCP-Polynoms zum TPS in Metern auf einem Gitter 20 × 20);
  `redirects` (Antworten, Weiterleitungen, andere Hosts als Zahl); `filter` (eine Suche ohne Bedingung, dann je Suchfilter
  des Eintrags eine mit einer Bedingung als CQL2 JSON: Anzahl Items und wie viele davon die Bedingung erfüllen; alle
  heißt, CDSE engt ein. Gewählt wird ein Wert, den manche, aber nicht alle Items der Suche ohne Bedingung haben, bei
  einem Bereich die untere Hälfte. Vor jeder Suche 5 s Abstand, nach einem `429` die Pause des Dialekts (30 s) und ein
  zweiter Versuch; ein Fehler mit Status und dem Wort aus dem Feld `error` der Antwort, etwa `WAF`); `stretch`
  (DN-Perzentile 2/50/98 der gröbsten Übersicht je Datei); `parallel` (zuerst je 4 Bereiche zu 16 KiB und zu 4 MiB
  nacheinander, eine Sekunde Abstand, als Gegenprobe ohne Gleichzeitigkeit; dann 1 bis 8 Bereiche zu 4 MiB gleichzeitig
  mit einem Key, die Grenze des `gateway` für den Speicher nur in diesem Schritt aufgehoben; je Antwort Status und
  S3-Code aus dem XML, etwa `403 AccessDenied`, und ein Fall: `ok`, `signature` (Key oder Signatur:
  `SignatureDoesNotMatch`, `InvalidAccessKeyId`, `RequestTimeTooSkewed`, …), `limit` (`429`, `503`, `SlowDown`, …),
  `denied` (`AccessDenied`: ein Recht oder eine Grenze, die CDSE nicht benennt), `other`, `no_answer`; längste Zeit;
  M4); `gdal_warnings` (je Schritt die Warnungen von GDAL und rasterio nach Art, dazu Python-Warnungen nach Kategorie;
  gezählt, keine Zeile ausgegeben; die Meldung von TPS zählt nicht, jede andere abgelehnte Option bricht ihren Schritt
  mit `gdal_option` ab, H28 = 1).
- **Last:** rund 800 Bereichsanfragen und 200–300 MB vom Speicher, 5 Suchen im Katalog (bei einem `429` je eine
  mehr), Dauer rund 12–17 min.
- Ergebnis: Otto gibt `lauf.txt` und `messung.json` zurück, ich trage sie in §9 ein. Liegt `opener_head` warm um mehr
  als das Doppelte über `vsicurl`, entscheidet Otto über den Ausweg (M5-46 G1 Option 2), bevor PR 2 Kacheln baut.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 599 -Name m5-47-messung
```

<!-- local-check:m5-47-messung -->
```powershell
# M5-47 PR 1, Messung mit Ottos CDSE-Key (Plan 4.2): Opener mit und ohne Kopfcache gegen /vsicurl/ je Kachel, ETag,
# TPS, Weiterleitungen, 1 bis 8 gleichzeitige Bereiche (M4), Filter, Stretch. Liest echte Dateien bei CDSE mit dem Key
# aus der Datei ausserhalb des Repos; der Key steht nie in Argumenten, Ausgabe oder Log. Image measure-tiles vom
# Branch, ohne Datenbank (--no-deps), schreibt nur nach $out.
$ErrorActionPreference = 'Stop'
$keyFile = $env:EARTHX_MEASURE_KEY_FILE
if (-not $keyFile) { $keyFile = Join-Path $env:USERPROFILE '.earthx\cdse-messung.json' }
if (-not (Test-Path -LiteralPath $keyFile -PathType Leaf)) {
    throw 'Key-Datei fehlt: EARTHX_MEASURE_KEY_FILE setzen oder %USERPROFILE%\.earthx\cdse-messung.json anlegen (Plan 4.2)'
}
$keyFull = (Resolve-Path -LiteralPath $keyFile).Path
$repo = (Get-Location).Path
if ($keyFull.StartsWith($repo + '\', [System.StringComparison]::OrdinalIgnoreCase)) {
    throw 'Die Key-Datei liegt im Repo; bitte ausserhalb ablegen.'
}
Write-Host 'Messung laeuft, rund 10 bis 15 Minuten ...'
$ErrorActionPreference = 'Continue'
docker compose run --rm --no-deps -T --build --entrypoint python -v "${keyFull}:/key/messung.json:ro" -v "${out}:/run" measure-tiles -m earthx.api.measure_keyed --key /key/messung.json --json /run/messung.json 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object { "$_" }
$code = $LASTEXITCODE
if ($code -ne 0) { throw "Messung mit Exit-Code $code beendet" }
if (-not (Test-Path -LiteralPath (Join-Path $out 'messung.json'))) { throw 'messung.json fehlt' }
Write-Host 'Fertig: messung.json und lauf.txt aus dem Ausgabeordner an Claude geben.'
exit 0
```
<!-- /local-check -->

### 4.3 Gesamtprobe mit PR 2

Overlay `keys` mit Silo wie M5-46 §11.3, erweitert für Kacheln mit Key. Die Probe braucht **keinen echten CDSE-Key**,
nur Silo als S3-Fixture mit dem synthetischen Anbieter `probe`:

- `prepare-keys` (ohne Netz) schreibt dazu **eine synthetische Szene** in das Volume `keyed-scene`. Sie hat die Form der
  GRD-COG von CDSE, nur kleiner: 2048 × 2048 UInt16, NoData 0, Blöcke 512, ZSTD, 2 Übersichten, 9 GCPs, kein
  Geotransform, ein Schachbrett aus Zahlen. Dazu kommt ihr Item.
- `setup-keys` legt die Szene in Silo, `load-keyed` das Item in pgstac (Funktion des Harvests, nur im Netz der Probe).
- `probe-keyed` ist dafür ein materialisierter Eintrag mit `gcp_tps`, `preview_tiles` und `overview: scenes` wie CDSE.
  Er kommt nur in die Katalogkopie der Probe, nie nach `backend/catalog`.
- Neue Schritte: `renew` (Silo gibt dem ersten Nutzer ein anderes Secret, Silo antwortet dann `SignatureDoesNotMatch`
  wie CDSE bei einem gelöschten Key) und `age` (stellt die Zeiten der Prüfung und die erste Ablehnung um 7 h zurück).
- **CDSE im Konto der Probe:** Im Data catalogue und im Panel „Account“ erscheint neben „Probe Space Agency“ auch
  „Copernicus Data Space Ecosystem“ mit dem Eintrag „Sentinel-1 GRD (CDSE)“, weil die Probe den Katalog des Images
  kopiert. **Dort keinen Key eingeben.** Die Probe hat ohnehin keinen Weg nach außen. Ein Key dort ergäbe „The key
  can't be checked at Copernicus Data Space Ecosystem right now“, und nichts würde gespeichert. Dass nichts in der Probe
  CDSE von selbst fragt, belegen `test_probe_asks_no_cdse.py` und `test_nothing_of_the_probe_reaches_cdse_by_itself`
  (§9a, Auflage).

Voraussetzung wie M5-46: Zertifikat der Probe aus `m6-35-ca` vorhanden und vertraut. Fangwerte zum Eintippen, erkennbar
unecht:

| Wofür | Key-ID | Secret |
|---|---|---|
| unbekannter Key (K3) | `AKIAPROBEUNBEKANNT01` | `probe-unbekannt-secret-0000-0000` |
| erster Nutzer von Silo (K5) | `AKIAPROBEGUELTIG0001` | `probe-gueltig-secret-0000-0001` |

**Start** (wie `m5-46-keys-start`, dazu die Szene in Silo und ihr Item in pgstac):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 608 -Name m5-47-keys-start
```

<!-- local-check:m5-47-keys-start -->
```powershell
# M5-47 PR 2, Gesamtprobe mit Overlay keys, Silo und einer Szene mit Key (Plan 4.3): wie m5-46-keys-start;
# prepare-keys (ohne Netz) schreibt dazu eine synthetische Szene mit GCPs und ihr Item ins Volume keyed-scene; nach dem
# up legt setup-keys Bucket, Pruefobjekt, Szene und die zwei Nutzer in Silo an, load-keyed das Item in pgstac (internes
# Netz probe, kein Harvest). Kein echter Key, keine echte Quelle: im Konto erscheint auch CDSE, dort keinen Key eingeben.
# AUSNAHME von kein up (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung
# Otto 19.12.2026, M5-46 G7): nur das Projekt earthx-stack-probe, seine Images earthx-stack-probe-*, das Image
# pgsty/silo per Digest (wird geladen) und der Ordner probe-ca neben $out (hier nur gelesen). Eigene Volumes und Netze,
# kein Wert aus .env. Ottos Stack bleibt unberuehrt. Ende mit m5-47-keys-end.
& .\scripts\stack-probe.ps1 -Action start -Out $out -Overlay keys
```
<!-- /local-check -->

**Browser-Schritte K1–K9** (Chrome oder Edge, nach dem Start; App `https://earthx.localhost`, Basic Auth `probe` /
`probe`; Mailpit `http://127.0.0.1:18026`; Wegwerf-Adresse `konto@probe.invalid`). „Expires on“ bleibt leer. Die Szene
liegt im Golf von Guinea, etwa 1° bis 2,1° O und 1° bis 2,1° N, Aufnahme 01.06.2024.

| # | Otto tut | erwartet |
|---|---|---|
| K1 | registrieren wie D2 (M6-35 §10.2); Data catalogue, Eintrag „Probe keyed dataset“ | Knopf „Unlock“ mit geschlossenem Schloss, Tooltip „Needs a key from Probe Space Agency“; daneben „Add“ (kein „Source“), kein Schloss neben dem Namen. „Sentinel-1 GRD (CDSE)“ ebenso, dort nichts tun |
| K2 | „Add“; Karte zur Szene, AOI als Rechteck über 0,9° bis 2,2° O und 0,9° bis 2,2° N, Zeitraum 01.06.2024 bis 02.06.2024, Suche | in der Zeile weiter „Unlock“, daneben jetzt „Remove“; nach der Suche, noch ohne Auswahl, der grüne Umriss der Szene an der Stelle der Vorschau, **kein Bild**; „Crop to AOI“ und „View whole scene“ gesperrt, Tooltip „Needs a key from Probe Space Agency“; „Download crop“, „Download full scene“ und „Process“ gesperrt, Tooltip „Not available yet for data that needs your own key“, kein Absatz |
| K3 | „Unlock“ mit dem unbekannten Key | im Formular „Key stored. Not confirmed by Probe Space Agency yet.“ mit (i) „A new key can take up to a day to work at Probe Space Agency.“ (keine zweite Zeile „Key stored.“); der Knopf heißt „Update key“, Schloss offen (Bügel klar angehoben) in der Warnfarbe, Tooltip „Key stored, not confirmed yet“; „Crop to AOI“ und „View whole scene“ frei; der grüne Umriss geht, die Karte fragt Kacheln, Silo kennt den Key nicht, **kein Bild** |
| K4 | Panel „Account“, Mülleimer bei „Probe Space Agency“ → „Remove key“ | wieder „Unlock“, Schloss zu, „Needs a key …“; „Crop to AOI“ und „View whole scene“ wieder gesperrt |
| K5 | „Unlock“ mit dem ersten Nutzer; dann bei der Szene „View whole scene“, auf z8 und dann auf z12 zoomen; „Add to layers“ | „Key stored.“, Knopf „Update key“, Schloss offen (Bügel klar angehoben) und grün, Tooltip „Key for Probe Space Agency is valid“; das Schachbrett erscheint bei jeder Zoomstufe scharf und lagerichtig im Umriss; die Layer-Zeile ohne Schloss, der Platz links neben dem Stift leer |
| K6 | Block `m5-47-keys-renew`; dann die Karte verschieben, sodass neue Kacheln geladen werden; danach den Data catalogue schließen und wieder öffnen (die Seite nicht neu laden, sonst ist die Ebene weg, §6.6) | neue Kacheln bleiben leer (`502`, der Key wird nicht gesperrt); nach dem Öffnen „Update key“ mit Schloss zu und rot, Tooltip „Probe Space Agency doesn't accept this key right now“, im Formular „Probe Space Agency doesn't accept this key right now.“; in der Layer-Zeile ⚠ links neben dem Stift, Tooltip „Key for Probe Space Agency not accepted – update it in the Data catalogue“; „Crop to AOI“ und „View whole scene“ gesperrt mit „Probe Space Agency doesn't accept this key right now“ |
| K7 | Block `m5-47-keys-age`; Data catalogue schließen und wieder öffnen | weiter wie K6 (zweite Ablehnung) |
| K8 | Block `m5-47-keys-age`; Data catalogue schließen und wieder öffnen; „Update key“ öffnen | dritte Ablehnung über 30 min: Knopf „Update key“, Schloss zu und rot, Tooltip „Key rejected – click to renew“, im Formular „Key rejected by Probe Space Agency. Enter a new one.“; die Layer-Zeile mit ⚠ „Key for Probe Space Agency not accepted – update it in the Data catalogue“, die Karte fragt keine Kacheln mehr; „Crop to AOI“ und „View whole scene“ gesperrt mit „Needs a key from Probe Space Agency“ |
| K9 | Panel „Account“ → „Delete account“ (wie D9); dann `https://earthx.localhost/keys` | `/keys` antwortet `401` |

Rückmeldung je Schritt: `K<n>: ok` oder `K<n>: FEHLER <Kurzfassung>`, dazu `$out\lauf.txt` von Start, Schritten und Ende.
K3, K5 und die Prüfungen von K6–K8 sind drei Eingaben und drei Prüfungen; die Grenze von fünf Eingaben je Stunde hält.
Zwischen K5 und K6 höchstens 10 min, sonst prüft schon das Laden in K6.

**Schritte während K6–K8** (laufendes Projekt; je ein Block):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 608 -Name m5-47-keys-renew
```

<!-- local-check:m5-47-keys-renew -->
```powershell
# M5-47 PR 2, Schritt renew vor K6 (Plan 4.3): step-renew gibt in Silo dem ersten Nutzer ein anderes Secret (der
# gespeicherte Key signiert danach falsch, Silo antwortet SignatureDoesNotMatch), age-keys stellt checked_at, den letzten
# Versuch und die erste Ablehnung jedes Keys in der Datenbank der Probe um 7 h zurueck. Die Fristen im Code bleiben fest.
# AUSNAHME (F7 = 1, Otto 18.12.2026, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung Otto 19.12.2026, M5-46
# G7): nur Schritte im laufenden Projekt earthx-stack-probe, mit den Images earthx-stack-probe-* und pgsty/silo per
# Digest. Ottos Stack bleibt unberuehrt.
& .\scripts\stack-probe.ps1 -Action step -Step renew -Out $out
```
<!-- /local-check -->

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 608 -Name m5-47-keys-age
```

<!-- local-check:m5-47-keys-age -->
```powershell
# M5-47 PR 2, Schritt age vor K7 und K8 (Plan 4.3): age-keys stellt checked_at, den letzten Versuch und die erste
# Ablehnung jedes Keys in der Datenbank der Probe um 7 h zurueck, damit das naechste Laden sofort prueft und die dritte
# Ablehnung nach den 30 min aus H23 liegt. Kein Wert eines Keys wird geaendert.
# AUSNAHME (F7 = 1, Otto 18.12.2026, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung Otto 19.12.2026, M5-46
# G7): nur Schritte im laufenden Projekt earthx-stack-probe, mit dem Image earthx-stack-probe-search. Ottos Stack bleibt
# unberuehrt.
& .\scripts\stack-probe.ps1 -Action step -Step age -Out $out
```
<!-- /local-check -->

**Ende** (auch nach einem Fehler beim Start): wie `m5-46-keys-end`. `check-keys` sucht die Fangwerte der Tabelle oben
und das neue Secret von `renew` in den Logs von `api`, `auth`, `proxy` und in der Datenbank. Es zählt die Prüfungen von
`api` (erwartet: `unknown/invalid_key_id` 1 aus K3, `valid/ok` 1 aus K5, `invalid/signature` 3 aus K6–K8) und die
Warnzeilen beider Schalter. Danach `identity.user_key: 0 Zeilen`.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 608 -Name m5-47-keys-end
```

<!-- local-check:m5-47-keys-end -->
```powershell
# M5-47 PR 2, Ende der Gesamtprobe (Plan 4.3): wie m5-46-keys-end; check-keys im internen Netz der Probe sucht die
# Fangwerte von K1-K9 und der Nutzer von Silo in den Logs und in der Datenbank, zaehlt die Pruefungen von api, die
# Warnzeilen der Schalter und die Zeilen von identity.user_key; es gibt nur Zahlen und Namen aus. Danach down -v (mit den
# Wegwerf-Secrets, dem Zertifikat von Silo, der Szene und der Katalogkopie unter $out\probe), Entfernen der Images
# earthx-stack-probe-* und des Images pgsty/silo per Digest, Kontrolle nichts uebrig.
# AUSNAHME von kein down (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung
# Otto 19.12.2026, M5-46 G7): nur das Projekt earthx-stack-probe, seine Images earthx-stack-probe-* und das Image
# pgsty/silo per Digest. Zertifikat und Wurzel der Probe bleiben. Ottos Stack bleibt unberuehrt.
& .\scripts\stack-probe.ps1 -Action end -Out $out
```
<!-- /local-check -->

Die Schritte N1–N8 aus M5-46 §11.3 gelten mit PR 2 nicht mehr so: Ein unbekannter Key wird seit H22 unbestätigt
gespeichert und ein entfernter Nutzer (`InvalidAccessKeyId`) löscht einen bestätigten Key nicht mehr (H23). K1–K9
ersetzen sie für dieses Overlay.

**Mit echten Daten danach** (ohne Block, in Ottos eigenem lokalen Stack, nicht in der Probe): Key nur im Browser über
„Unlock“ (`PUT /keys/cdse`) eingeben, nie in einem Befehl, einer Datei des Repos oder einem Log. Eine Szene von
„Sentinel-1 GRD (CDSE)“ suchen, „View whole scene“, Kacheln bei z8 und z12 ansehen.

---

## 5. Fangwerte und Tests (Fehlerfälle, falsche Eingaben, zweckfremde Nutzung)

- **Sperre:** jede Raster-Route des `tiler` und von `api` mit einem Eintrag mit `W3`: `403` mit `X-EarthX-Locked`,
  keine Anfrage am Fixture-Server.
- **`/keyed/`:** ohne Sitzung, ohne Key, Key `invalid`, `expired`, Key eines anderen Anbieters, Eintrag ohne `W3`
  (`404`); `private, no-store` auf jeder Antwort samt Fehlern; Reihenfolge: Ohne gültigen Key wird kein Cache gelesen
  (Spion auf Item-, Kopf- und Statistik-Cache).
- **Kopfcache:** Treffer nur hinter der Prüfung; `412` verwirft; Antwort ohne ETag füllt nicht; `200` statt `206`;
  falsches `Content-Range`; Kopf über 512 KiB; Ablauf nach 5 min; LRU über 64 MB; zwei Nutzer, zwei Fangwerte: jede
  Signatur gehört dem Fragenden.
- **Grenze je Key:** 10 gleichzeitige Kacheln eines Kontos → nie mehr als die Zahl je Prozess am Fixture-Server; zwei
  Konten zählen getrennt; Teilung 0 ist ein Startfehler.
- **Ablehnung:** 20 gleichzeitige Kacheln mit `SignatureDoesNotMatch` → genau eine Prüfung; ungültig löscht und gibt
  `403`; nicht erreichbar behält und gibt `502`; `429`/`5xx` starten keine Prüfung.
- **Katalog:** Dialekt gegen synthetische Antworten nach S1–S5 (Paging, leere Seite, fehlende Assets, href außerhalb des
  Präfixes, fremder Host im href, Item ohne GCPs).
- **Registry:** echte Zeilen laden (`test_registry_smoke_offline.py`); `check_object` mit `..`, Query, doppeltem `/`.
- **Fangwerte** (`backend/tests/canaries.py`): Kachel, Statistik, Ablehnung, Abbruch mitten im Lesen; danach kein Fangwert
  in Logs, Antworten, Datenbank, Statistik-Cache, Kopfcache-Schlüsseln.
- **Datenbankabfragen je Kachel** (`adr/0034` §14): gezählt im Integrationstest, mit und ohne den 60-s-Cache (H12).

---

## 6. Dateien, Schnitt, Abhängigkeiten

### 6.1 Dateien

| Datei | Änderung | PR |
|---|---|---|
| `backend/catalog/datasets/sentinel-1-grd-cdse.yaml` (neu), `providers.yaml`, `hosts.yaml` | Eintrag, Zeile `cdse`, Hosts | 1 |
| `backend/earthx/catalog/registry.py`, `hosts.py`, `profiles.py`, `api/dependencies.py`, `api/coverage_route.py` | `AdapterKind` `cdse-stac-v1`, `coverage.same_as` (H3), `search_interval_s` (S5) | 1 |
| `backend/earthx/adapters/stac_api.py`, `spec.py`, `discovery/health.py` | Dialekt nach S1–S5 (STAC 1.0, Pause nach `429`), Gesundheitsprüfung | 1 |
| `backend/earthx/readers/keyed.py`, `cog.py`, neu `readers/head_cache.py`, `readers/key_limits.py` | `KeyedAsset`, TPS über dem Opener, Kopfcache, Grenze je Key | 1 |
| `backend/earthx/gateway/client.py`, `slots.py`, `errors.py`, `api/federating_client.py` | `without_waiting()` und `HostBusy`: die Suche wartet nie auf CDSE (§3.10) | 1 |
| `backend/earthx/access/tiles.py`, `mosaic_tiles.py` | `credential` und `account` durchreichen (G9); `resolve.py` bleibt | 1 |
| `backend/earthx/api/key_lock.py` (neu), `tiler.py`, `area_statistics.py`, `intake.py` | Sperre für `W3`; Auftrag `409` bis M5-48 | 1 |
| `backend/earthx/api/measure_keyed.py`, `readers/keyed_probe.py` (neu) | Messwerkzeug (§4.2); die signierten Anfragen bleiben in `readers` | 1 |
| `backend/earthx/api/keyed_tiles.py` (neu), `main.py`, `identity/keys.py` | Routen `/keyed/`, Prüfung vor Cache, 60-s-Cache, `recheck` | 2 |
| `deploy/proxy/Caddyfile`, `compose.prod.yaml`, `docker-compose.yml` | Route `/keyed/*`, `EARTHX_KEYED_INSTANCES` | 2 |
| `frontend/src/catalogue.ts`, `components/DataCatalogue.tsx`, `LayerManager.tsx`, `store.ts`, Tests, `e2e/data-catalogue.cjs` | §3.9 | 2 |
| `deploy/probe/keys/*`, `scripts/stack-probe.ps1`, `docs/lokale-pruefung.md` | Gesamtprobe §4.3 | 2 |
| `backend/tests/…` | §5 | 1, 2 |
| `docs/…` | `adr/0034` Nachtrag (§5.4: Kacheln über `api`; §7.3: Teilung), `architekturplan.md` 12.3, Leitfaden, Log, dieser Plan | 1, 2 |

### 6.2 Schnitt (H17)

| PR | Inhalt | Richtwert [A] |
|---|---|---|
| **PR 1** (dieser Branch, im selben Draft-PR wie der Plan) | Eintrag, `providers.yaml`, `hosts.yaml`, Dialekt; `KeyedAsset`, TPS, Kopfcache, Grenze je Key, `access` mit `credential`; Sperre für `W3` in `tiler` und `api`; Messwerkzeug und Block | Code ~500, Tests ~600 |
| **PR 2** (zweiter `claude/`-Branch, von `main` nach dem Merge von PR 1) | `/keyed/` in `api`, Prüfung vor jedem Cache, 60-s-Cache, Ablehnung → Prüfung, Proxy und Compose, Oberfläche, Filter der Warnung `SRC_METHOD` (H21, mit `is_spline_warning` aus PR 1), Bestätigung von Keys mit Migration (H22–H24, §3.11), Cache für Blöcke je Key (H30), Gesamtprobe, Blöcke | Code ~450, Tests ~550 |

Beide über dem Richtwert 400; die Tests machen den Großteil aus. Mit PR 1 erscheint der Eintrag mit Schloss und „Source“;
ein gespeicherter Key wird am echten Prüfobjekt geprüft, Kacheln gibt es erst mit PR 2.

### 6.3 Läufe in der Sitzung

Nacheinander, Pfade sortiert, nie zwei Läufe gleichzeitig: die neuen und geänderten Tests unter
`backend/tests/catalog/`, `backend/tests/earthx/adapters/`, `backend/tests/earthx/readers/`, `backend/tests/earthx/access/`,
`backend/tests/earthx/api/`, `backend/tests/integration/` (Keys, Kacheln, Fangwerte), `test_registry_smoke_offline.py`,
`test_no_outbound_outside_gateway.py`, `test_module_boundaries.py`, `test_plans_layout.py`, `test_decision_log_format.py`;
bei Dateien unter `deploy/` immer auch `backend/tests/test_deploy_setup.py` (dazu `test_deploy_probe.py`,
`compose/test_compose_prod.py`, `compose/test_proxy.py`); `ruff check backend`; `PYTHONPATH=backend lint-imports --config
.importlinter`; im Frontend `npx tsc -b --pretty false`, `npm run lint`, Vitest der geänderten Dateien,
`e2e/data-catalogue.cjs`. Die volle Suite prüft die CI.

### 6.4 Abhängigkeiten und `.github/`

- **Keine neue Abhängigkeit.** TPS und Polynom macht GDAL; Kopfcache und Grenze mit der Standardbibliothek.
- **Nichts unter `.github/`:** Fixtures laufen in `pytest` ohne Netz; `tests_live/` sammelt die CI nicht ein; die
  Probe läuft nur bei Otto. `compose.prod.yaml` bekommt kein neues Secret (H6 = 1), also keinen Platzhalter in `ci.yml`.

---

### 6.5 Stand PR 1 (20.12.2026)

Gebaut wie §3.1–§3.7 und §9a, mit diesen Präzisierungen:

- **STAC 1.0:** CDSE liefert 1.1; der Dialekt setzt die Items auf 1.0.0 um (§9a), wie es der Item-Vertrag verlangt.
- **Kopfcache nur für Dateien mit Kopf vorn:** `header_end` liest die IFDs und nimmt den Kopf nur, wenn alle IFDs und
  alle Werte, auf die sie zeigen, vor dem ersten Datenblock liegen (COG). Bei einem `GTiff` mit IFD hinten bleibt der
  Cache leer. Gefüllt wird nur aus der Antwort mit `ETag`, gelesen nur mit `If-Match`.
- **`412` beim Öffnen** verwirft den Kopf, das Öffnen beginnt einmal neu. **`412` beim Lesen** einer Kachel verwirft den
  Kopf und endet als `KeyedReadFailed("changed")`; die Route in PR 2 fragt dann einmal neu.
- **Grenze je Key:** `KeyLimits` auf dem Loop des `gateway`, je (Konto, Anbieter) `floor(connections_per_key /
  EARTHX_KEYED_INSTANCES)`. Die Variable liest erst PR 2 beim Start von `api`; PR 1 bringt Teilung, Startfehler und
  Tests.
- **Sperre:** zusätzlich nimmt die Auftragsannahme Einträge mit `W3` mit `409` nicht an (Jobs mit Key: M5-48).
- **Kette:** Der Eintrag läuft nicht in der synthetischen Kette über `/vsicurl/`, sondern in
  `tests/catalog/test_keyed_entry_chain.py` (Suche, Prüfung des Keys, Kachel mit TPS über den Opener). Das trägt
  `path_checked_at: 2026-12-20` von `cdse`.
- **Werte des Keys nur in `readers`:** Das Messwerkzeug signiert nicht selbst; `readers/keyed_probe.py` stellt die
  signierte Bereichsanfrage und die Kopfzeilen für `/vsicurl/` (Test `test_only_readers_read_the_values`).
- **Suche ohne Collections** fragt jetzt auch den Katalog von CDSE (ohne Key, §3.2); die Tests der föderierten Suche
  zählen ihn mit. Der Vektor des Eintrags für die Suchbewertung ist mit dem festen Modell des Images berechnet, das
  Prozess-Fixture mit `scripts/write-process-fixtures.py` erzeugt.
- **Live-Smoke:** `tests_live/test_registry_smoke.py` fragt den Katalog von CDSE ohne Key (Collection und eine Suche),
  wie bei jeder Quelle; Speicher und Key nie.
- **Umfang:** Code rund 1 650 Zeilen (davon Eintrag rund 200, Messwerkzeug rund 450), Tests rund 1 400 ohne Fixtures; deutlich über dem
  Richtwert, wie in §6.2 angekündigt, aber mehr als geschätzt.

### 6.6 Stand PR 2 (23.12.2026)

Gebaut wie §3.4, §3.8, §3.9, §3.11, §4.3 und §9a, mit diesen Präzisierungen und Abweichungen:

- **Obergrenze von `/keyed/` (H6):** 8 gleichzeitige Anfragen je Prozess. Die neunte wartet höchstens 2 s und bekommt
  dann `503` mit `Retry-After: 2` und `no-store`; die Suche läuft weiter (Test). **Abweichung:** kein eigener Thread-Pool
  mit 8 Plätzen. Eine Middleware begrenzt die Anfragen, die Lesevorgänge laufen im gemeinsamen Pool. Die Wirkung ist
  dieselbe: höchstens 8 Kacheln mit Key belegen ihn.
- **Unbestätigt** steht in der Datenbank als `status = 'unchecked'`, ohne eigene Spalte `confirmed_at`; `/keys` antwortet
  `unconfirmed`. Für „derzeit nicht nutzbar“ kam die Spalte `unknown_since` dazu (Migration 065).
- **Übersichtsrouten** gibt es unter `/keyed/` nicht: Der Eintrag hat `overview: scenes` und keinen Ersatz.
- **Jobs mit Key** (`op` an einer Kachel, Auftragsannahme): `409` bis M5-48, wie mit PR 1.
- **„expired“ statt „rejected“ (H11):** Die Antwort, die einen Key löscht, behält dafür den Tag, den der Nutzer angegeben
  hatte; nur diese eine Antwort.
- **Oberfläche (§3.9):** „Add“ neben „Unlock“; ein Eintrag mit Key kommt nicht in die Auswahl des ersten Besuchs. Kacheln
  fragt die Karte nur, wenn `/keys` den Key als `valid`, `unconfirmed` oder `unavailable` meldet, sonst Umriss ohne
  Bild. Auch Mosaik, Reihenfolge der Szenen, Pixel und Statistik laufen über `/keyed/`. Eine `403` einer Kachel unter
  `/keyed/` holt `/keys` einmal neu, höchstens alle 10 s. Download und Processing sind gesperrt mit dem Tooltip „Not
  available yet for data that needs your own key“; das Processing-Panel schließt sich bei einem solchen Datensatz.
  Texte nach Otto, 23.12.2026 (§9a), im Leitfaden in der Zeile „Unlock“.
- **Proxy:** `/keyed` und `/keyed/*` gehen an `api`, im Caddyfile und im Dev-Server. `EARTHX_KEYED_INSTANCES` setzt kein
  Dienst: Es gibt einen Prozess `api`, das ist der Grundwert 1, und der Name enthält `KEY`, gehörte also in eine Datei
  (`test_it_names_no_value_of_a_secret`). Ein Test hält fest, dass der Grundwert zur Zahl der Prozesse passt.
- **Stack-Probe:** eine synthetische Szene in Silo statt einer Kachel aus dem Testcode (§4.3); `probe-keyed` wird dafür
  materialisiert, `path_checked_at` des Anbieters `probe` steht auf dem Tag dieses PRs. `load-keyed` startet `load.py` mit `PYTHONPATH=/app`, weil das Skript `earthx` importiert und das Paket im Image nur unter `/app` liegt (Befund der Gesamtprobe vom 23.12.2026). Ein Test verlangt das für jeden Dienst der Probe, der ein solches Skript startet.
- **Gesamtprobe (Otto, 23.12.2026 16:00–17:00, Stand `4e32acc6`):** Start grün; K1 und K3–K9 bis auf die Befunde unten
  wie erwartet: das Schachbrett bei z8 und z12 scharf und lagerichtig, „Key rejected by Probe Space Agency. Enter a new
  one.“ nach der dritten Ablehnung, `/keys` nach „Delete account“ `401`. K2 erst mit richtig gezeichneter AOI.
- **Zweite Probe (Otto, 23.12.2026 bis 18:48, Stand `38e763bd`):** K1–K9 bis auf vier Punkte wie erwartet. Gebaut in PR 2:
  1. Das Schloss eines unbestätigten Keys steht in der Warnfarbe der App (`--accent-2`, auch `.tip.warn`; ein Token `--warn`
     gibt es nicht), Rot bleibt für nicht angenommen, abgelehnt, abgelaufen.
  2. Das offene Schloss (`LockOpenIcon`) ist Lucides `lock` mit um 4 angehobenem Bügel, beide Schenkel gezeichnet, nur in
     `icons.ts`; Bilder der Zustände in `frontend/e2e/m5-47/` und im PR-Text.
  3. Ohne nutzbaren Key zeichnet die Karte nach der Suche an Stelle der Vorschau die Umrisse derselben Treffer (die der
     offenen Gruppe, sonst alle in der AOI), auch ohne Auswahl, im Grün der Umrisse der Abdeckung und in der Lage der
     Vorschau unter den Umrissen der Auswahl (`mapLayers.ts::lockedOutlines`). Neu ist das nur für Datensätze mit Key: Die
     anderen zeigen an dieser Stelle ihre Vorschau, ein Fall für UI-14 ist es nicht. Ein Key, der kommt oder geht, zeichnet
     neu.
  4. Die Zeile im Layer-Manager hat einen festen Platz für ⚠ links neben dem Stift, leer ohne Warnung; dort stehen die
     Warnung eines abgelaufenen Ergebnisses und die eines Keys. Der Platz des Downloads bleibt bei ihnen leer. Dreizehn
     Plätze statt zwölf; Raster im Leitfaden §4.
- **Befunde der Gesamtprobe, alle in PR 2:**
  1. „Crop to AOI“ und „View whole scene“ (bzw. „Crop and merge to AOI“, „View merged scenes“) sind ohne nutzbaren Key
     gesperrt mit „Needs a key from <Anbieter>“. Frei sind sie mit einem gültigen Key und mit einem unbestätigten, weil
     erst die erste Kachel ihn bestätigt (H22). Nimmt der Anbieter den Key gerade nicht an, nennt der Tooltip das:
     „<Anbieter> doesn't accept this key right now“.
  2. „Unlock“ bzw. „Update key“ steht immer da, neben „Add“ oder „Remove“.
  3. Knopf und Schloss: ohne Key „Unlock“, Schloss zu; sonst „Update key“, das Schloss im Knopf offen und grau
     (unbestätigt), offen und grün (gültig) oder zu und rot (derzeit nicht angenommen, abgelehnt, abgelaufen), Tooltips wie
     bisher. Das Schloss neben dem Namen entfällt. Das Formular zeigt den Status, sein Knopf heißt ebenfalls „Update key“
     und ersetzt den Key; „Remove key“ bleibt.
  4. Layer-Manager: kein Schloss. ⚠ am Platz des Downloads, wie bei einem abgelaufenen Ergebnis, nur wenn der Key die
     Ebene nicht zeigen kann: „Key for <Anbieter> not accepted – update it in the Data catalogue“ (derzeit nicht
     angenommen, abgelehnt), „Key for <Anbieter> expired – update it in the Data catalogue“ (abgelaufen) und „No key for
     <Anbieter> – add one in the Data catalogue“ (entfernt). Mit gültigem oder unbestätigtem Key steht nichts, ebenso,
     solange `GET /keys` noch nicht geantwortet hat (kein Aufblitzen beim Laden). Der Download einer solchen Ebene ist
     gesperrt wie der der Auswahl (H13).
  5. Ebenen nach dem Neuladen: nicht in PR 2 (H32 = 2). Die Seite speichert heute Ebenen für keinen Datensatz; dass sie
     einen Reload überleben, kommt als eigene Aufgabe M6-39 nach dem Merge von #608. Die Schritte K6–K8 laden deshalb die
     Seite nicht neu, sondern öffnen den Data catalogue noch einmal, der `/keys` liest.
  6. Processing-Panel: bleibt, „Process“ ist gesperrt und nennt den Grund im Tooltip.
- **Umfang:** Code rund 1 570 Zeilen, Tests rund 1 880 ohne Fixtures; deutlich über dem Richtwert und über der Schätzung
  in §6.2 (rund 450 und 550). Der größte Teil sind `/keyed/` mit Gate und Ablehnung, die Bestätigung von Keys mit
  Migration und die Szene der Probe.
- **Keine neue Abhängigkeit**, nichts unter `.github/`.

## 7. Fragen an Otto

**H1 — Verhältnis zum anonymen Sentinel-1 GRD aus Earth Search?**
1. Eigener Eintrag `sentinel-1-grd-cdse` daneben; kein Ersatz unter `min_zoom`, weil die COGs 6 innere Übersichten
   haben (F7: Szene selbst bei jedem Zoom); der anonyme Eintrag bleibt für alle ohne Key **(Empfehlung)**
2. Der CDSE-Eintrag ersetzt den anonymen (der geht nach `retired.yaml`); ohne Key gibt es dann kein Sentinel-1-Bild
3. Beides: eigener Eintrag und der anonyme als Ersatz unter `min_zoom` (widerspricht F7 „Ersatz nur ohne innere
   Übersichten“, bräuchte deine Änderung von F7)

**H2 — Woher kommen die Items?**
1. Aus dem STAC von CDSE (`sentinel-1-grd`, nur COG) über einen neuen handgeschriebenen Dialekt `cdse-stac-v1`,
   föderiert, anonym; Werte aus deinen Messpunkten S1–S5 **(Empfehlung)**
2. OData-Katalog von CDSE mit eigenem Adapter (kein STAC; mehr Code)
3. Items aus Earth Search, Pfad bei CDSE abgeleitet (Earth Search kennt die CRC des COG-Produkts nicht; ohne Auflisten,
   die `gateway` für signierte Anfragen nicht erlaubt, nicht ableitbar)

**H3 — Coverage, falls der STAC von CDSE nicht aggregiert (S4)?**
1. Coverage aus dem STAC von CDSE, wenn S4 eine Aggregation zeigt; sonst H3 Option 2 als dokumentierte Ausnahme
   **(Empfehlung)**
2. Coverage des anonymen Earth-Search-Eintrags (dieselben GRD-Produkte, Archiv bei CDSE seit 2014 umgesetzt [S]), mit
   Satz in `limitations`
3. Coverage aus den Footprints der Suche (nur Footprints, keine Dichte über die Zeit)

**H4 — Prüfobjekt?**
1. Das `manifest.safe` eines frühen IW-GRD-COG-Produkts, von dir lokal gewählt und gemessen (S6); der Pfad steht in
   `providers.yaml` als ausdrückliche Ausnahme von „keine Item-IDs im Repo“ (öffentlicher Produktname, kein Nutzer, keine
   AOI) **(Empfehlung)**
2. Wie 1, aber der Pfad kommt aus der Konfiguration des Servers (neue Variable), `check_object` wird optional; ohne Wert
   antwortet `PUT /keys/cdse` `503`
3. Eine Datei unter `auxdata/` (die Doku nennt keine; nur wenn du dort eine kleine, stabile findest)

**H5 — Lizenz und `results_shareable` (F6)?**
1. Lizenzblock wie `sentinel-1-grd` (Sentinel Data Legal Notice, K2, Stufe `processing`), `results_shareable: true`;
   Jobs mit Key bis M5-48 mit `409` gesperrt **(Empfehlung)**
2. Wie 1, aber `results_shareable: false` (ein weitergegebener Ergebnis-Link verlangt einen Key)
3. Stufe `catalog` bis M5-48 (dann keine Kacheln in M5-47)

**H6 — Wo laufen Kacheln mit Key (`adr/0034` §5.4, Nachtrag 19.12.)?**
1. In `api` unter `/keyed/…`, gebaut aus der Fabrik des `tiler`; nur `api` hält S29; der `tiler` bleibt ohne Secret und
   sperrt `W3` mit `403` **(Empfehlung)**
2. Der `tiler` bekommt S29, `identity-pgpass` und die Sitzung (zwei Dienste mit S29, T13; Platzhalter in `ci.yml` nötig)
3. Eigener Dienst `tiler-keys` mit S29 (trennt Key-Daten, kostet einen Container mit 1–2 GB)

**H7 — Grenze je Key über alle Instanzen?**
1. Feste Teilung je Prozess: `floor(Anteil / EARTHX_KEYED_INSTANCES)`, gezählt je Konto und Anbieter; Anteil bis M5-48 =
   4, danach die Teilung aus M5-48; Teilung 0 ist ein Startfehler **(Empfehlung)**
2. Zähler in Postgres je Konto und Anbieter (exakt, auch mit dem Worker; eine Datenbankrunde je Bereichsanfrage)
3. Nur je Prozess (erfüllt „über alle Instanzen“ nur mit einer `api`)

**H8 — Kopfcache?**
1. Wie §3.6: Kopf bis zum ersten Datenblock, höchstens 512 KiB, 5 min, 64 MB je Prozess, Schlüssel URL mit ETag im
   Eintrag, `If-Match` auf jeder späteren Anfrage, `412` verwirft **(Empfehlung)**
2. Ohne `If-Match` (falls CDSE es nicht achtet), Lebensdauer 60 s
3. Je Konto getrennt (C1 statt C1a; jeder Nutzer liest den Kopf selbst)

**H9 — Entzerrung über die GCPs?**
1. TPS wie `adr/0018` F1 und der anonyme Eintrag; Kosten im Messblock **(Empfehlung)**
2. GCP-Polynom (Ordnung nach dem Messblock), wenn TPS je Kachel deutlich teurer ist und die Abweichung unter 10 m bleibt
3. Eigenes Gitter aus dem `geolocationGrid` der Annotation (dieselben Punkte wie die GCPs, mehr Code, kein Gewinn [A])

**H10 — Ablehnung `InvalidAccessKeyId`/`SignatureDoesNotMatch` an einer Kachel?**
1. Startet die Prüfung nach §6.3 mit der Sperre aus G5 (höchstens eine je Key und 10 min); ungültig löscht und gibt
   `403` mit `X-EarthX-Locked`, sonst bleibt der Key und die Kachel gibt `502` **(Empfehlung)**
2. Der Code der Kachel gilt selbst als Urteil (löscht ohne Prüfung)

**H11 — Abgelaufener Key (nach deiner Messung)?**
1. Gilt als ungültig und wird gelöscht, wenn der Code `InvalidAccessKeyId`, `SignatureDoesNotMatch` oder ein eigener,
   eindeutiger Code ist (Audit `key_expired` bei eigenem Code); bei `AccessDenied` bleibt er nach G4 **(Empfehlung)**
2. Zeile bleibt mit Status `expired`, bis der Nutzer ihn entfernt

**H12 — Geöffneter Key im Speicher?**
1. Höchstens 60 s je Prozess (`adr/0034` §5.3), geleert bei `PUT`, `DELETE`, Löschen nach Ablehnung und Löschen des Kontos
   im selben Prozess **(Empfehlung)**
2. Kein Cache: jede Kachel liest und öffnet die Zeile

**H13 — Was schaltet der Key in M5-47 frei?**
1. Kachel, TileJSON, Statistik je Szene (für den Stretch) und Punktwert; Zuschnitt, Download, Jobs und Ergebnis-Links mit
   M5-48 **(Empfehlung)**
2. Dazu schon Zuschnitt und Download

**H14 — Statistik von Daten mit Key?**
1. Nicht in Postgres, nur flüchtig im Prozess hinter der Prüfung (C1a) **(Empfehlung)**
2. In Postgres je Konto

**H15 — Vergleichsweg im Messblock?**
1. `/vsicurl/` mit einer Signatur je Pfad in `GDAL_HTTP_HEADERS`, nur im Messwerkzeug; GDAL sieht das Secret nie
   (M5-46 §2) **(Empfehlung)**
2. `/vsis3/` mit deinem Key in einer `rasterio.Session`, nur im Messwerkzeug

**H16 — Oberfläche?**
1. Wie §3.9: „Add“, Kacheln nur mit gültigem Key unter `/keyed/`, Schloss in der Layer-Zeile, `403` holt `/keys` neu,
   Processing und Zuschnitt gesperrt mit Tooltip **(Empfehlung)**
2. Ohne gültigen Key nicht hinzufügbar

**H17 — Schnitt?**
1. Wie §6.2: PR 1 auf diesem Branch im selben Draft-PR wie der Plan, PR 2 auf einem zweiten `claude/`-Branch
   **(Empfehlung)**
2. Plan-PR allein, PR 1 und PR 2 je auf einem neuen `claude/`-Branch

**H18 — Reihenfolge Messung und Bau?**
1. PR 1 baut alles aus §6.2 und liefert den Messblock; PR 2 beginnt erst nach deiner Messung und deiner Entscheidung zum
   Ausweg **(Empfehlung)**
2. Messwerkzeug als erster Commit von PR 1 mit eigenem Block, damit du früher misst; der Rest von PR 1 danach

**H20 — Suche ohne `collections` und CDSE (§3.10, nach der Auflage vom 20.12.2026)?**
1. **(Empfehlung)** Ein Eintrag mit `coverage.same_as` wird bei einer Suche ohne `collections` nicht gefragt, nur wenn
   die Suche ihn nennt. Heute betrifft das nur `sentinel-1-grd-cdse`, der dieselben Szenen hat wie der anonyme Eintrag.
   - Vorteil: Die Takte bleiben für Suchen, die CDSE gewählt haben, und dieselbe Szene erscheint nicht doppelt.
   - Folge: Die Szenensuche ohne Datensatz (UI-13) findet einen Namen mit `_COG` nicht. Den Namen ohne `_COG` findet sie
     im anonymen Eintrag.
2. Wie gebaut: CDSE wird gefragt und unter Last ausgelassen.
3. Zusätzlich alle föderierten Einträge nach Fläche und Zeit aussortieren. Das ist eine eigene Aufgabe und ändert die
   Suche über alle Quellen.

---

**H21 — Die Warnung `SRC_METHOD` im Log des `tiler`?** (§9.1) Sie entsteht bei jedem `WarpedVRT` über GCPs, also bei
jeder Kachel eines GCP-Eintrags, und sagt nichts Falsches über das Ergebnis.
1. In `readers/cog.py` genau diese eine Meldung beim Bau des VRT herausfiltern (fester Text, nur diese Art); alle
   anderen Warnungen von GDAL bleiben, Test dazu. Mit PR 2 **(Empfehlung)**
2. So lassen
3. Warten, bis rasterio Transformer-Optionen getrennt annimmt

**H22 — `PUT /keys`: Ein frisch eingegebener Key bekommt `InvalidAccessKeyId`?** (§9.2)
1. Bis zu drei Versuche, eine Sekunde auseinander, jeder über eine neue Verbindung nach neuer Namensauflösung und,
   wo die Auflösung mehrere Adressen nennt, an eine andere als der vorige. Ein `206` genügt: gültig. Gemischt: gültig,
   die Oberfläche sagt „Key accepted; it may take a few minutes until it works everywhere“. Ungültig nur, wenn alle
   Versuche ablehnen (`InvalidAccessKeyId` oder `SignatureDoesNotMatch`). `429`, `5xx` und keine Antwort bleiben
   „nicht erreichbar“ wie bisher. Braucht im `gateway` eine Anfrage über eine neue Verbindung an eine gewählte Adresse
   der Prüfung (`check_url` bleibt davor). Mit PR 2 **(Empfehlung)**
2. Wie 1, aber bei „alle lehnen ab“ zunächst „wird geprüft“ und eine zweite Runde nach einigen Minuten, bevor die
   Oberfläche „rejected“ sagt
3. So lassen: eine Antwort entscheidet

**H23 — Gespeicherte Keys: wann löschen?** (`adr/0034` §6.3, M5-46 §4.2; §9.2)
1. Eine Ablehnung löscht nicht mehr sofort. Die Zeile merkt sich den Zeitpunkt der ersten Ablehnung; gelöscht wird
   erst, wenn jede Prüfung nach H22 (alle Versuche lehnen ab) über mindestens 30 Minuten mindestens dreimal abgelehnt
   hat, mit der bestehenden Sperre von höchstens einer Prüfung je Key und 10 Minuten. Bis dahin gilt der Key als
   „wird geprüft“, Kacheln mit ihm antworten wie bei einer Ablehnung, aber ohne Löschen. Liegt ein angegebenes
   `expires_on` in der Vergangenheit, wird bei der ersten Ablehnung gelöscht (H11). Die 30 Minuten passe ich an Ottos
   Messung der Ausbreitung an. Braucht eine Spalte (Migration), Nachträge in `adr/0034` §6.3 und M5-46 §4.2. Mit PR 2
   **(Empfehlung)**
2. Löschen nach der ersten Prüfung, bei der alle Versuche nach H22 ablehnen, ohne Zeitfenster
3. Nie selbst löschen: als abgelehnt markieren und dem Nutzer zeigen

**H24 — Kachel: eine einzelne `403` an einer Bereichsanfrage?** (§3.8, §9.2)
1. Bei `InvalidAccessKeyId` oder `SignatureDoesNotMatch` einmal über eine neue Verbindung, nach neuer Auflösung und
   wo möglich an eine andere Adresse, wiederholen, innerhalb der Grenze je Key. Kommt dann `206`, läuft die Kachel
   weiter, und das Log zählt den Fall (eine Zahl, keine Adresse). Lehnt auch der zweite Versuch ab, startet die
   Prüfung nach §3.8 (mit H22). Derselbe Weg im `gateway` wie H22. Mit PR 2 **(Empfehlung)**
2. Keine Wiederholung; die Prüfung startet sofort (sie versucht nach H22 ohnehin mehrfach)
3. Wiederholung ohne neue Verbindung

**H25 — Messung: hängt die Ablehnung an der Adresse?** (§9.2)
1. Das Messwerkzeug zählt je Antwort die Nummer der Adresse, über die sie kam (1, 2, … in sortierter Reihenfolge der
   aufgelösten Adressen), nie die Adresse selbst; dazu je Adresse eine gezielte Gegenprobe (4 Bereiche nacheinander nur
   über diese Adresse). Gebaut über einen eigenen Resolver des Werkzeugs, der nur Adressen aus der echten Auflösung
   zurückgibt; am `gateway` ändert sich nichts. Im selben PR 1, vor dem vierten Lauf **(Empfehlung)**
2. Nur die Nummer je Antwort zählen, ohne gezielte Gegenprobe
3. Nicht messen; Ottos Beobachtung der DNS-Antworten genügt

**H26 — `PUT /keys`: `InvalidAccessKeyId` und „nicht erreichbar“ gemischt, ohne `206`?** (§3.11) Beispiel: drei
Versuche `InvalidAccessKeyId`, zwei `503`.
1. Wie „alle `InvalidAccessKeyId`“: speichern als unbestätigt, mit demselben Hinweis. Nur wenn kein Versuch eine
   Antwort zum Key gab (alle „nicht erreichbar“), `503` und nicht speichern **(Empfehlung)**
2. `503`, nicht speichern; der Nutzer gibt den Key später neu ein

**H27 — `SignatureDoesNotMatch` an einem gespeicherten, noch unbestätigten Key?** (§3.11) Ein solcher Key hatte nie
einen `206`; die Regel mit 3 Prüfungen über 30 Minuten gilt nach H23 für bestätigte Keys.
1. Sofort löschen wie bei `PUT` (H22), Audit `key_rejected` mit Code **(Empfehlung)**
2. Dieselbe Regel wie für bestätigte Keys (3 Prüfungen über 30 Minuten)

**H28 — Die Warnung zu `SRC_METHOD` als Fehler behandeln?** (§9.3) Beleg: TPS greift bei jeder Übersicht und jedem
Zoom, zu korrigieren ist nichts. Die Warnung lässt sich mit rasterio 1.5.2 aber nicht vermeiden: Sie entsteht, weil
rasterio die Option an die Warp-Optionen **und** an den Transformer gibt. Sie ist also das Zeichen, dass die Option
übergeben wurde. Als Fehler behandelt, schlüge jede Kachel eines GCP-Eintrags fehl.
1. Genau diese Meldung wird nicht mehr gezählt: Das Messwerkzeug lässt sie aus `gdal_warnings` weg, `tiler` und `api`
   filtern sie (H21, PR 2). Jede **andere** Warnung „… does not support option …“ beim Öffnen eines Lesers ist ein
   Fehler: im Messwerkzeug bricht sie den Schritt mit `failed: gdal_option` ab, ein Test öffnet jeden GCP-Leser und
   verlangt, dass keine andere solche Warnung kommt. Dass die Option weiter beim Transformer ankommt, halten die Tests
   aus §9.3 fest; ändert rasterio das Verhalten, schlagen sie fehl. Messwerkzeug und Test in PR 1, Filter in PR 2,
   kein neuer Lauf **(Empfehlung)**
2. Die Meldung vermeiden: das entzerrte VRT selbst als XML schreiben, mit `GCP_TPS` nur beim Transformer, auch über
   dem Opener. Danach wäre auch diese Meldung ein Fehler. Eigener VRT-Schreiber, ein neuer Weg für jede Kachel mit GCPs
   und ein neuer Lauf
3. So lassen: zählen wie bisher, Filter nach H21

**H29 — Was misst `vsicurl` ab dem zweiten Lesen?** (§9.3) Kein Fehler der Zählung, sondern der Cache von GDAL, und
die Warmwerte sind deshalb nicht vergleichbar:
- Gezählt werden die Zeilen von GDAL, die einen echten Abruf melden (`CPL_DEBUG`, `counting_gdal_lines`). Ein Lesen
  aus dem Cache schreibt keine solche Zeile. Die Zählung geht nicht am `gateway` vorbei: `/vsicurl/` läuft mit den
  Optionen aus `gateway.gdal`, nur nicht über dessen HTTP-Client.
- `tile_gdal_options` setzt einen Cache von 256 MiB für Bereiche von `/vsicurl/` (`CPL_VSIL_CURL_CACHE_SIZE`,
  `TILER_CURL_CACHE_BYTES`). Er gilt für den ganzen Prozess und über das Schließen einer Datei hinaus; GDAL merkt sich
  auch die Größe der Datei.
- Jede Zeile außer `first` ist der **Median von fünf** Kacheln (`REPEATS`). Bei einer neuen Zoomstufe holt die erste
  der fünf die Blöcke, die übrigen vier lesen aus dem Cache; der Median ist 0 Anfragen und 0 KiB. Der Opener hat keinen
  Cache für Blöcke (H30) und holt jedes Mal neu.
- Vergleichbar sind nur die kalten Werte, also die Zeilen `first` (§9.3). Ein neuer Lauf ist nur nötig, wenn H28 den
  Weg der Kacheln ändert (H28 Option 2). Für einen solchen Lauf würde das Messwerkzeug auch je Zoomstufe den ersten
  Wert ausgeben.

**H30 — Cache für Blöcke beim Lesen mit Key (PR 2)?** (§9.3) Ab z10 liest eine Kachel 1,7–4,5 MiB, weil die Blöcke
1024 × 1024 groß sind und eine Kachel meist an einem bis vier Blöcken liegt. Benachbarte Kacheln lesen dieselben
Blöcke. Entwurf: im Prozess, hinter der Prüfung des Keys, LRU mit Grenze in MiB, Schlüssel (href, ETag, Bereich).
Gefüllt wird mit `If-Match` auf den ETag aus dem Kopfcache; ein `412` löscht alle Einträge der Datei mit ihrem Kopf.
Lebensdauer 5 Minuten wie der Kopfcache (§3.6), nichts auf Platte, nichts über Prozesse hinweg.
1. **Getrennt je Key**, also je (Konto, Anbieter) im Schlüssel: gesamt 256 MiB je Prozess, höchstens 64 MiB je Konto.
   Daten aus dem Cache gehen nie an ein anderes Konto. Ob sie es dürften, fragt der Anwalt (R29 in
   `docs/plans/m6/m6-12-oeffentlicher-betrieb.md`); erst nach einer Antwort käme ein gemeinsamer Cache in Frage
   **(Empfehlung, Otto)**
2. Gemeinsam für alle Keys desselben Anbieters, wie der Kopfcache (C1a): weniger Abrufe bei CDSE, aber Daten eines
   Abrufs mit Key A gingen an Nutzer B. Erst nach der Antwort auf R29
3. Kein Cache für Blöcke; die Größe der Blöcke bleibt die Last von CDSE

**H31 — Wie viele gleichzeitige Bereiche je Key?** (§9.3) Bis 4 gleichzeitige Bereiche zu 4 MiB dauert der längste
höchstens rund 2 s, ab 5 sind es 4–6 s. CDSE lehnt bis 8 nichts ab, wird aber langsamer. Das ist schon gebaut:
`KeyLimits` (§3.7, H7 = 1) lässt je (Konto, Anbieter) über alle Prozesse höchstens `connections_per_key = 4` Anfragen
gleichzeitig laufen. Jede weitere wartet auf einen Platz und wird nicht abgelehnt; die Wartezeit zählt ins Budget der
Kachel. Der Schritt `parallel` hebt diese Grenze nur für die Messung auf.
1. So lassen: 4 je Key, darüber warten. Die Messung bestätigt die Zahl aus der Doku von CDSE. Die Teilung zwischen
   Kacheln und Jobs bleibt bei M5-48 **(Empfehlung, Otto)**
2. 3 je Key, damit ein Abruf des Kopfs neben drei Blöcken nie über 4 kommt
3. Höher als 4: widerspricht der Doku von CDSE und den Zeiten ab 5

**H32 — Ebenen nach dem Neuladen der Seite?** (Gesamtprobe, Befund 5; beantwortet: 2, Otto 23.12.2026, §9a) Heute speichert die Seite keine Ebene, für keinen
Datensatz: `layers` beginnt nach dem Laden leer, und nichts schreibt Ebenen in den Browser. So hat es Otto am 28.10.2026
festgelegt (`docs/plans/nach-m4-backlog.md` Nr. 46: „Ein Neuladen ohne Projekt bleibt wie heute (Auswahl weg); kein
eigenes Wiederherstellen der Sitzung im Browser“; gespeichert wird später im Reiter „Projects“). Nur über „Sign in“
kommt ein vollständiger Auftrag des Processing-Panels zurück, und den gibt es bei Daten mit Key nicht. Ebenen mit Key
gehen also genauso verloren wie alle anderen.
1. So lassen, wie am 28.10.2026 entschieden. Ebenen kommen mit „Projects“ zurück, die Regeln aus Befund 4 gelten dann
   unverändert. K6–K8 öffnen den Data catalogue neu, statt die Seite neu zu laden **(Empfehlung)**
2. Alle Ebenen im Browser speichern und nach dem Laden wiederherstellen: eine eigene Aufgabe außerhalb von M5-47, weil sie
   die Entscheidung vom 28.10.2026 ändert und jeden Datensatz betrifft
3. Nur Ebenen mit Key speichern: widerspricht „wie alle anderen“

## 8. Nicht in M5-47

Jobs mit Key, Fehlerarten `credential_rejected`/`quota_exhausted` im Job, Provenienz `access: user_key`, Teilung
Kacheln/Jobs (M5-48); Zuschnitt und Download mit Key (H13); Umgestaltung zu „Unlocked“ (UI-14); SLC und weitere
CDSE-Datensätze; Kalibrierung aus der Annotation (M5-31, DS-05d); Grenze je IP am Proxy (M6-12 Teil B).

## 9a. Antworten (Otto, 20.12.2026)

**H1–H18 = 1** (Empfehlung), mit diesen Ergänzungen:

- **H4:** Ausnahme freigegeben (Otto 20.12.2026): Der Pfad des Prüfobjekts (öffentlicher Produktname, kein Nutzer, keine
  AOI) steht in `providers.yaml`. Eingetragen auch in `adr/0034` §8.2.
- **H5:** `results_shareable: true` gilt bis zur Rechtsklärung. Vor dem öffentlichen Betrieb bestätigt der Anwalt die
  Weitergabe: `docs/go-live.md` V12, Anwaltsagenda R28 in `docs/plans/m6/m6-12-oeffentlicher-betrieb.md` §5.
- **H6:** `/keyed/` in `api` bekommt eine eigene Obergrenze gleichzeitiger Anfragen, damit Kacheln mit Key die Suche
  nicht verdrängen. **Wert:** höchstens **8** Anfragen unter `/keyed/` zugleich je `api`-Prozess, gelesen in einem eigenen
  Pool von 8 Fäden (nicht im gemeinsamen Pool der übrigen Routen); eine weitere wartet höchstens 2 s auf einen Platz,
  sonst `503` mit `Retry-After: 2` und `no-store`. Grund [A]: `api` hat 4 CPU; eine Kachel mit TPS braucht rund 0,1–0,3 s
  CPU (DS-04 §11), 8 gleichzeitige lassen der Suche mindestens die Hälfte; mehr als 8 bringen bei 4 Verbindungen je Key
  (§3.7) einem Nutzer ohnehin nichts. Konstante im Code (`KEYED_CONCURRENT`), Tests in PR 2: die 9. Anfrage wartet, nach
  2 s `503`; eine Suche läuft währenddessen ohne Wartezeit.
- **H11:** Den Code eines abgelaufenen Keys reicht Otto nach; bis dahin gilt die Tabelle aus M5-46 §4.2.
- **S5, Auflage:** Der Dialekt `cdse-stac-v1` hält einen festen Takt von höchstens **1 Anfrage je Sekunde über alle
  Instanzen** (Zeile in `hosts.yaml`), wertet `429` als Pause ohne sofortigen zweiten Versuch und lädt Seiten nicht
  parallel.

**Nachtrag (Otto, 20.12.2026, nach PR 1):**

- **H19 = 1:** NRT-Produkte gelten als endgültig (`states: [final]`, keine Anzeige). Ob es zu einer Aufnahme zwei Items
  mit verschiedener `product:timeliness_category` gibt, prüft Otto als Messpunkt.
- **Live-Smoke = 1:** `tests_live/test_registry_smoke.py` fragt den Katalog von CDSE ohne Key ab, nie den Speicher.
- **Auflage Suche:** Eine Suche wartet nie auf CDSE. Ist der Takt verbraucht, antwortet sie ohne CDSE mit dem
  bestehenden Hinweis auf eine ausgelassene Quelle. Gebaut in PR 1 (§3.10). Die Prüfung des Ergebnisraums ergab die
  Frage H20 (§7).
- **H11 = 1 (Ottos Messung 21.12.2026):** Ein abgelaufener CDSE-Key liefert bei `GET` mit `Range: bytes=0-0`
  `SignatureDoesNotMatch`, wie ein gerade gelöschter Key. Abgelaufen, gelöscht und Tippfehler sind damit nicht zu
  unterscheiden.
  - Der Key gilt als ungültig, seine Zeile wird gelöscht (§3.8).
  - Es gibt keinen eigenen Code, deshalb kein Audit `key_expired`; `key_rejected` genügt.
  - Hat der Nutzer `expires_on` angegeben und liegt es in der Vergangenheit, darf die Oberfläche „expired“ statt
    „rejected“ sagen; gebaut wird das mit der Oberfläche in PR 2.
  - PR 1 braucht keinen Code: `readers/key_check.py` und `readers/keyed.py` werten `SignatureDoesNotMatch` schon als
    ungültig. Eingetragen auch in `adr/0034` §6.3 und M5-46 §4.2.
- **Nebenbefund Zeitlimit (Otto, 21.12.2026):** Ein erster Aufruf ohne Zeitlimit hing minutenlang, mit 10 s für
  Verbindung und Lesen kam die Antwort sofort. Geprüft: `gateway` hat für beide Hosts von CDSE feste Grenzen, Verbindung
  5 s (`Policy.connect_timeout_s`) und Lesen 15 s (`read_timeout_s`). `hosts.yaml` setzt für sie kein eigenes
  `timeout_s`; jede Anfrage trägt die Grenzen.
  - Die Prüfung des Keys hat zusätzlich 5 s insgesamt (`CHECK_TIMEOUT_S`); der Vergleichsweg über GDAL setzt
    `GDAL_HTTP_CONNECTTIMEOUT` und `GDAL_HTTP_TIMEOUT` aus derselben Policy.
  - Nichts nachzuziehen. Tests in `test_registry_policy.py` halten die Grenzen fest und prüfen, dass jede Anfrage an
    beide Hosts sie trägt.
  - Anmerkung außerhalb von M5-47: Die Namensauflösung (`resolve_host`, `getaddrinfo`) hat im `gateway` keine eigene
    Grenze. Es gilt die des Systemresolvers.
- **H20 = 1:** Ein Eintrag mit `coverage.same_as` wird nur gefragt, wenn die Suche ihn nennt. Eine Suche ohne
  `collections` lässt ihn aus, die Szenensuche ohne Datensatz (UI-13) eingeschlossen. Gebaut in PR 1
  (`_all_collection_ids`); Test
  `test_api_federating.py::TestFederatedSearch::test_an_entry_with_the_scenes_of_another_is_asked_only_when_named`.
- **Messblock, erster Lauf (Otto, 20.12.2026 19:54, Stand `a405f777`):** Er brach sofort mit „measure failed:
  ValueError“ ab, ohne weitere Ausgabe. Seitdem nennt ein Abbruch seinen Schritt (§4.2), die Ursache zeigt der nächste
  Lauf.

- **Messblock, zweiter Lauf (Otto, 21.12.2026, Stand `193988eb`):** Er lief durch, die Kernmessung fehlte. Befund und
  Folgen in §9.1. Gebaut: Nachfüllen des Kopfs (§3.6); im Messwerkzeug je Weg fehlertolerante Kacheln, `/vsicurl/`
  ohne `HEAD`, Probe des Kopfs, S3-Code und Fall je Antwort in `parallel` mit Gegenprobe nacheinander, Status und Wort
  in `filter` mit Takt, Warnungen gezählt (§4.2). Der dritte Lauf folgt mit einem neuen Key.
- **H21 = 1 (Otto, 21.12.2026):** Genau die Meldung „… warp options does not support option SRC_METHOD“ wird mit PR 2
  im `tiler` und in `api` herausgefiltert (fester Text, nur diese eine Meldung). Test: Diese Meldung erscheint nicht
  mehr im Log, andere Warnungen von GDAL kommen weiter durch. TPS ist davon nicht berührt (§9.1).
- **Messblock, dritter Lauf (Otto, 21.12.2026 19:55, Stand `03102e97`):** Befund in §9.2. Ein frischer Key wird bei
  CDSE nicht überall zugleich angenommen; Folgen als H22–H25 (§7), noch nicht gebaut. Otto misst, wie lange es dauert,
  bis ein neuer Key überall gilt.
- **Suchfilter als CQL2 JSON (Otto, 21.12.2026):** Die Query-Erweiterung antwortete mit `sat:orbit_state` `400`, ohne
  Filter kamen 50 Treffer. Der Dialekt `cdse-stac-v1` schreibt die Bedingungen jetzt mit `filter-lang: cql2-json`
  (`stac_api.cql2_json`, Tests in `test_cdse_stac.py`); der Schritt `filter` des Messwerkzeugs prüft jeden Suchfilter
  einzeln (§4.2). Gebaut in PR 1.
- **Nachmessung zu Lauf 3 (Otto, 21.12.2026):** Nur eine Adresse im DNS, auch gezielt gemischt; Ursache hinter dem Load
  Balancer von CDSE (§9.2). Die Anfrage an eine andere oder gewählte Adresse entfällt in H22 und H24.
- **Annahme zu den Codes (Otto, 21.12.2026):** Unbekannter Key `InvalidAccessKeyId`, gelöschter oder abgelaufener Key
  `SignatureDoesNotMatch`; je einmal gemessen. Das Audit `key_rejected` schreibt den Code (§3.11; Spalte mit der
  Migration aus H23 in PR 2).
- **H22 = 1 mit Änderungen (Otto, 21.12.2026):** bis zu 5 Versuche, jeder über eine neue Verbindung; ein `206` genügt;
  ein `SignatureDoesNotMatch` lehnt sofort ab; alle `InvalidAccessKeyId`: speichern als unbestätigt mit Hinweis „Key
  saved, but the provider has not confirmed it yet. New keys can take a while to become active.“; der erste `206` bei
  normaler Nutzung bestätigt; gemischt heißt bestätigt, ohne Hinweis. PR 2, §3.11.
- **H23 = 1 mit Änderungen (Otto, 21.12.2026):** Ein bestätigter Key wird erst nach mindestens 3 Prüfungen über
  mindestens 30 Minuten gelöscht, bei denen jedes Mal alle Versuche `SignatureDoesNotMatch` ergeben; `expires_on` vorbei
  löscht sofort. `InvalidAccessKeyId` allein löscht einen bestätigten Key nie („derzeit nicht nutzbar“). Ein
  unbestätigter Key wird gelöscht, wenn er 24 h nach dem Anlegen noch keinen `206` hatte, geprüft bei der nächsten
  Nutzung oder Prüfung ohne Hintergrundjob, Audit `key_rejected`. Migration und Nachträge in `adr/0034` §6.3 und M5-46
  §4.2 (eingetragen). PR 2, §3.11.
- **H24 = 1 (Otto, 21.12.2026):** einmal über eine neue Verbindung wiederholen, danach die Prüfung nach H23; bleibt es
  ein Fehler, antwortet die Kachel `502`, der Key wird nicht gesperrt. PR 2, §3.8, §3.11.
- **H25 = 3 (Otto, 21.12.2026):** keine Messung je Adresse; das Messwerkzeug zählt je Schritt die Codes wie bisher.
- **H26 = 1 (Otto, 22.12.2026):** `InvalidAccessKeyId` und „nicht erreichbar“ gemischt, ohne `206`: speichern als
  unbestätigt mit demselben Hinweis; `503` nur, wenn kein Versuch eine Antwort zum Key gab. PR 2, §3.11.
- **H27 = 1 (Otto, 22.12.2026):** `SignatureDoesNotMatch` an einem gespeicherten, unbestätigten Key löscht sofort wie
  bei `PUT`, Audit `key_rejected` mit Code. PR 2, §3.11.
- **Code im Audit und Text „derzeit nicht nutzbar“ (Otto, 22.12.2026):** Die Spalte `code` am Audit kommt wie geplant
  mit der Migration in PR 2. Den Text „The provider does not accept this key at the moment.“ bestätigt Otto mit PR 2.
- **Ausbreitung eines neuen Keys (Otto, 22.12.2026):** zwischen 15 Minuten und etwa 21 Stunden (§9.2); die 24 Stunden
  für unbestätigte Keys bleiben.
- **Ausweg aus M5-46 G1 (Option 2) entfällt (Otto, 22.12.2026):** Der Opener ist kalt schneller als `/vsicurl/`, und die
  Warmwerte von `/vsicurl/` sind nicht vergleichbar (H29). Es bleibt beim Opener über `gateway` (§9.3).
- **H28 = 1 (Otto, 22.12.2026), gebaut in PR 1:** Die Ausnahme greift nur bei genau dieser Meldung mit genau dieser
  Option. rasterio schreibt GDALs eine Meldung auf zwei Wegen: `CPLE_NotSupported in warp options does not support
  option SRC_METHOD` (Fehlerbehandlung beim Öffnen) und `CPLE_NotSupported:warp options does not support option
  SRC_METHOD` (Prüfung beim Lesen). Nur diese beiden Texte, Zeichen für Zeichen, sind `readers.cog.SPLINE_WARNINGS`
  (`is_spline_warning`). Jede andere Meldung „… does not support option …“, auch dieselbe Option in einer anderen
  Liste oder mit anderem Text davor oder danach, ist `is_unsupported_option` und ein Fehler.
  - **Messwerkzeug:** Die Meldung von TPS wird nicht mehr gezählt. Jede andere abgelehnte Option zählt als
    `unsupported option` und bricht ihren Schritt mit `failed: gdal_option` ab.
  - **Tests:** `test_gcp_tps.py::TestOnlyTheSplinesWarningIsAllowed` öffnet jeden GCP-Leser auf der Platte, mit dem
    kleinen und dem großen Fixture, und zeichnet Kacheln bei z10, z13 und z16; erlaubt ist nur die Meldung von TPS.
    Derselbe Test steht für den Weg mit Key in `test_keyed_reader.py`. Ein Test zeigt, dass eine andere unbekannte
    Warp-Option (`NOT_AN_OPTION`) weiter als Fehler gilt, und ein Fall im Messwerkzeug, dass sie ihren Schritt
    abbricht.
  - Der Filter in `tiler` und `api` (H21, PR 2) nimmt dieselbe Prüfung. Kein Lauf 5 (Otto).
- **H30 = 1 (Otto, 22.12.2026), Bau in PR 2:** Cache für Blöcke getrennt je Key, also je (Konto, Anbieter) im
  Schlüssel, gesamt 256 MiB je Prozess, höchstens 64 MiB je Konto, Lebensdauer 5 Minuten, nichts auf Platte. Ergänzt:
  - Wird ein Key gelöscht oder abgelehnt, werden seine Einträge im Cache sofort geleert. Das gilt für jeden Weg: den
    Nutzer, die Prüfung nach `adr/0034` §6.3 und H23, und die Löschung eines unbestätigten Keys nach 24 Stunden.
  - Inhalte aus dem Cache kommen nie in Logs, auch kein href und kein Bereich. Zählungen ohne Schlüssel sind erlaubt.
  - Ob Daten aus dem Cache an andere Konten gehen dürfen, fragt der Anwalt (R29 in M6-12, passt so).
- **H31 = 1 (Otto, 22.12.2026):** 4 gleichzeitige Bereiche je Key über alle Prozesse, darüber warten; so gebaut
  (`KeyLimits`, §3.7). Die Teilung zwischen Kacheln und Jobs bleibt bei M5-48.
- **Onboarding-Check bei Key-Pflicht (Otto, 22.12.2026), gebaut in PR 1:** Die CI von #599 war rot mit
  „sentinel-1-grd-cdse: tile: answered 403“, weil der Check eine Kachel ohne Key holt. Die CI bekommt nie einen Key,
  auch nicht als GitHub-Secret.
  - **Befund:** Die `403` kommt nicht von CDSE, sondern von der Sperre im `tiler` (§3.4, `api/key_lock.py`), vor jeder
    Anfrage an die Quelle. CDSE wird ohne Key nie gefragt. Belegt ist deshalb die Antwort der Plattform: Status `403`,
    `X-EarthX-Locked: cdse`, `Cache-Control: private, no-store`, Text „'sentinel-1-grd-cdse' is read with your own key
    of …“. Eine Ablehnung von CDSE selbst (etwa `403 AccessDenied`) hieße, dass eine Anfrage ohne Key den Speicher
    erreicht hat; das wäre ein Fehler.
  - **Kachel und Statistik:** Der Check verlangt genau diese Antwort. `200` ist ein Fehler („the lock does not hold“),
    ebenso jeder andere Status, eine `403` ohne den Kopf des Anbieters und eine Antwort ohne `no-store`.
  - **Job:** Er braucht ebenfalls einen Key. Verlangt wird die Ablehnung der Annahme mit `409` (§3.1, H13); läuft der
    Kern trotzdem oder kommt ein anderer Status, ist das ein Fehler.
  - **Anfragen:** Erreicht eine Anfrage des Eintrags einen Key-Host aus `providers.yaml`, ist der Eintrag rot.
  - **Ohne Key wie bisher:** Erreichbarkeit, STAC und Suche (Schritte 1 und 2). Andere Schritte des Checks brauchen
    keinen Key.
  - **Tests:** `test_onboarding_check_offline.py` mit dem Fixture `tests/fixtures/cdse/search_page.json`, dem echten
    `tiler` und der echten Annahme. Die Sperre gilt als bestanden; eine Kachel ohne Key, jede andere Antwort, ein
    gelaufener oder anders abgelehnter Job und eine Anfrage an den Key-Host gelten als Fehler.
  - Nachtrag in `adr/0031` §6.3. Die Kachel mit Key ist durch Lauf 4 belegt (§9.3) und kommt mit PR 2 in die Gesamtprobe.
- **Weitere rote Tests der CI (22.12.2026), seit Stand `a405f777` rot, behoben in PR 1:**
  - **Grenze des Katalogs:** `hosts.yaml` gab `stac.dataspace.copernicus.eu` `connections: 1`. `api` und `tiler` teilen
    jede Grenze (M6-11 Q9), und eine Grenze unter ihrer Zahl gibt trotzdem jedem einen Platz, zusammen also zwei
    (`test_compose_prod.py`). Jetzt `connections: 2`, ein Platz je Prozess wie bisher tatsächlich. Die Rate von 1 Anfrage
    je Sekunde über beide hält weiter `search_interval_s`, das jeder Prozess doppelt so lang nimmt (S5).
  - **Filter-Smoke (`tests_live/test_search_filters_live.py`):** Er fragt einen Eintrag mit `coverage.same_as` (heute
    CDSE) nicht mehr. Dessen Quelle zählt keine Treffer und kennt keine Aggregation (S3, S4), und die Suchfilter sind
    die des anonymen Eintrags (die Registry prüft das, H3) und wurden mit Key gemessen (§9.3). Die Nachbildung im
    Trockenlauf wählt den Eintrag einer Collection entsprechend; ein Test hält fest, dass der anonyme Eintrag weiter
    gefragt wird.
  - **Stack-Probe (`deploy/probe/keys/prepare.py`, M5-45):** Sie lehnte jede `providers.yaml` mit einem Anbieter ab,
    seit PR 1 steht dort `cdse`. Jetzt fügt sie ihren synthetischen Anbieter `probe` neben die vorhandenen und lehnt
    nur ab, wenn der Katalog `probe` oder dessen Hosts schon nennt. Echte Anbieter bleiben unverändert in der Kopie;
    die Probe liest nie mit ihnen. Folge für die Prüfblöcke der Probe: Im Konto erscheint neben „Probe Space Agency“
    auch CDSE als Anbieter.

**Folgen für PR 1 aus den Messpunkten:**

- Assets: Daten `vv`, `vh`, `hh`, `hv`; Hilfs-Assets `safe_manifest`, `schema-*`, `thumbnail`. `Product` und die
  `alternate.https` (nur OIDC) liest die Plattform nie; `thumbnail` liegt auf einem fremden Host und wird ebenfalls nicht
  gelesen (kein Host außerhalb der Key-Hosts, `adr/0034` §8.1).
- `asset_href_rewrites`: `s3://eodata/` → `https://eodata.dataspace.copernicus.eu/eodata/` (Pfad-Stil).
- `properties._private` entfernt der Dialekt beim Lesen jedes Items, bevor jemand es sieht (Test).
- CDSE liefert STAC 1.1 (Bandfelder `nodata`, `data_type` am Asset, `proj:code`). Der Item-Vertrag verlangt 1.0.0
  (`adr/0011` §5.3); der Dialekt setzt wie früher der EOPF-Adapter die Bandfelder in `raster:bands` und `proj:code` in
  `proj:epsg` (`null` bei reiner GCP-Verortung) um.
- Paging: `rel=next` mit `POST` und `token` im Body, nacheinander, ohne `numberMatched`.
- Suchfilter wie beim anonymen Eintrag (`sat:orbit_state`, `sat:relative_orbit`, `sar:instrument_mode`,
  `sar:polarizations`). Zuerst in der Query-Erweiterung wie bei Earth Search geschrieben; die antwortete in Lauf 3 mit
  `400`. Seitdem als CQL2 JSON (Otto, 21.12.2026, §9a): `=` und `or` für Werte, `>=` und `<=` für Bereiche, `and`
  zwischen Eigenschaften, `a_overlaps` für `sar:polarizations` (eine Liste). Ob CDSE jede dieser Formen einengt, prüft
  der Messblock je Suchfilter (§4.2).
- Coverage nach H3 Option 2: die des anonymen Eintrags `sentinel-1-grd`, mit Satz in `limitations`.
- Gruppierung je Überflug über `eopf:datatake_id` statt `s1:datatake_id`.

**NRT gegen `adr/0038` (Auftrag Otto, 20.12.2026):** `adr/0038` regelt Einträge mit zwei Ständen
(`updates.states: [provisional, final]`), deren Items die Quelle unter **derselben** ID durch endgültige Werte ersetzt, und
setzt Materialisieren voraus (`detect: units` nur mit `item_holding: materialized`; §3.1, §3.2). Der CDSE-Eintrag ist
föderiert wie der anonyme, der dieselben Produkte als `states: [final]` führt. `product:timeliness_category` sagt, wie
schnell ein Produkt erzeugt wurde, nicht, dass seine Werte vorläufig sind [A]; ob CDSE ein NRT-Produkt später durch ein
anderes Produkt derselben Aufnahme ersetzt (neue ID, etwa nach einer Neuprozessierung), ist nicht belegt. Darum **H19**
(unten). PR 1 setzt bis zur Antwort `states: [final]` wie der anonyme Eintrag; das ändert nur eine Zeile.

**H19 — NRT-Produkte (`product:timeliness_category` `NRT-3h`)?**
1. Wie endgültige Produkte behandeln (`states: [final]`, keine Anzeige), wie beim anonymen Eintrag; `adr/0038` greift
   nicht, weil nichts unter derselben ID ersetzt wird. Messpunkt für dich: Gibt es zu einer Aufnahme (gleiches
   `eopf:datatake_id`, gleiche Zeit) zwei Items mit verschiedener `product:timeliness_category`? Wenn ja, wählt die Suche
   das spätere, und H19 kommt neu auf **(Empfehlung)**
2. Satz in `limitations` („recent scenes are near-real-time products“) und das Warndreieck aus `adr/0038` §3.7 bei Items
   mit `NRT-3h`, ohne Ersetzungsregel
3. Als vorläufig nach `adr/0038` führen (verlangt Materialisieren; scheidet bei rund 950 Produkten am Tag aus, §3.2)

- **PR 1 gemergt, CI-Korrekturen angenommen (Otto, 23.12.2026):** `hosts.yaml` `connections: 2` für den Katalog von
  CDSE, Filter-Smoke ohne Einträge mit `coverage.same_as`, Stack-Probe mit `probe` neben `cdse`: so angenommen.
- **Auflage Stack-Probe (Otto, 23.12.2026), belegt mit PR 2:** In der Stack-Probe erreicht nichts CDSE von selbst: kein
  Harvest, keine Prüfung, keine Suche beim Start. Nur ein Key, den Otto im Browser eingibt, darf zu CDSE führen. Befund
  am Code [P]: Die Probe hat keinen Weg nach außen. Jeder Dienst außer Proxy und Mailpit sitzt nur im internen Netz
  `probe` (`deploy/probe/compose.yaml`), es gibt dort weder `tiler` noch Harvest noch Worker. Damit erreicht in der Probe
  auch ein im Browser eingegebener Key CDSE nicht: `PUT /keys/cdse` antwortet `503` („can't be checked“), und nichts wird
  gespeichert. Der Test in PR 2 hält beides fest: (a) kein Dienst der Probe mit `api` hat einen Weg nach außen, und
  (b) `api` mit dem Katalog der Probe fragt beim Start, bei `GET /keys` ohne gespeicherten Key und bei einer Suche ohne
  `collections` keinen Host von CDSE.
  **Gebaut (PR 2):** (a) `test_nothing_of_the_probe_reaches_cdse_by_itself` in `test_deploy_probe.py`: kein Dienst der
  Probe startet `tiler`, Harvest, Discovery oder Worker, keine Datei der Probe nennt einen Host von CDSE; das Netz bleibt
  intern (bestehender Test). (b) `tests/integration/test_probe_asks_no_cdse.py`: `api` startet mit dem Katalog des
  Images, den die Probe unverändert kopiert, und zeichnet jeden Host auf, den der Prozess fragt. Start, Katalog, Suche
  ohne `collections` und `/keyed/` ohne Sitzung fragen keinen der beiden Hosts von CDSE. Die Gegenprobe zeigt, dass eine
  Suche, die den Eintrag nennt, den Katalog von CDSE fragt. `GET /keys` ohne gespeicherten Key prüft nichts
  (`test_user_key_check.py`).
- **Umfang PR 2 (Otto, 23.12.2026):** so lassen, kein eigener PR für die Gesamtprobe.
- **Hinweistexte (Otto, 23.12.2026), ersetzen die Vorschläge zu H22, H23 und H13:** Leitfaden „Key stored.“, Anbieter
  beim Namen, Erklärung ins (i), Sperrgrund als Tooltip ohne Punkt.
  1. Unbestätigt: im Formular „Key stored. Not confirmed by <Anbieter> yet.“ mit (i) „A new key can take up to a day to
     work at <Anbieter>.“; Tooltip am Schloss „Key stored, not confirmed yet“.
  2. Derzeit nicht nutzbar: „<Anbieter> doesn't accept this key right now.“ (Tooltip am Schloss ohne Punkt).
  3. Abgelaufen: „Key for <Anbieter> expired. Enter a new one.“
  4. Kein Absatz; Download und Processing gesperrt mit dem Tooltip „Not available yet for data that needs your own key“.
  Eingetragen in `docs/ui/leitfaden.md` (Zeile „Unlock“), in den Tests und in K1–K9 (§4.3).
- **Gesamtprobe, Befunde 1–6 (Otto, 23.12.2026):** „Crop to AOI“ und „View whole scene“ ohne nutzbaren Key gesperrt mit
  „Needs a key from <Anbieter>“; „Unlock“ bzw. „Update key“ immer in der Zeile; das Schloss im Knopf (zu, offen grau,
  offen grün, zu rot) statt neben dem Namen; im Layer-Manager kein Schloss, ⚠ nur bei einem Key, der die Ebene nicht
  zeigen kann; das Processing-Panel bleibt, wie es ist. Gebaut wie §6.6.
- **Zweite Probe, vier Punkte (Otto, 23.12.2026):** das unbestätigte Schloss in der Warnfarbe statt Grau; das offene Schloss
  deutlicher offen (Lucide oder nur `icons.ts`, Bild im PR-Text); ohne Key die Umrisse der Treffer an der Stelle der
  Vorschau anderer Datensätze; ⚠ links neben dem Stift, auch das eines abgelaufenen Ergebnisses, mit festem Platz. Gebaut wie
  §6.6.
- **H32 = 2 (Otto, 23.12.2026):** Ebenen sollen einen Reload überleben; Otto ändert damit seine Entscheidung vom
  28.10.2026 (`docs/plans/nach-m4-backlog.md` Nr. 46). Nicht in #608, sondern als eigene Aufgabe **M6-39** nach dem Merge
  von #608. K6–K8 bleiben mit „Data catalogue neu öffnen“. Für Ebenen mit Key gilt dann Befund 4 unverändert.
- **Tooltips am ⚠ (Otto, 23.12.2026), angenommen:** „Key for <Anbieter> not accepted – update it in the Data catalogue“
  (nicht angenommen, abgelehnt), „Key for <Anbieter> expired – update it in the Data catalogue“ (abgelaufen), „No key for
  <Anbieter> – add one in the Data catalogue“ (entfernt).
- **Browser-Schritte von PR 2 (Otto, 23.12.2026):** Sie brauchen keinen echten CDSE-Key, nur Silo als S3-Fixture mit dem
  synthetischen Anbieter `probe` (§4.3). Im Konto der Probe erscheint neben „Probe Space Agency“ auch CDSE; die
  Prüfblöcke sagen, dass dort kein Key eingegeben wird. Prüft Otto danach mit echten Daten in seinem eigenen lokalen
  Stack, gibt er den Key nur im Browser über `PUT /keys` ein, nie in einem Befehl. Key und Key-Datei bleiben bei Otto, bis
  PR 2 gemergt ist. Die Hinweistexte bestätigt Otto mit PR 2.

## 9. Messergebnisse

Die Messpunkte von Hand stehen in §4.1 und §9a.

### 9.1 Messblock, zweiter Lauf (Otto, 21.12.2026, Stand `193988eb`)

| Schritt | Ergebnis | Befund und Folge |
|---|---|---|
| `check` | `valid` | |
| `head` | 6 Übersichten, 210 bzw. 273 GCPs, Pixel wie gemessen; `head_bytes` und `file_mb` leer | Kein Kopf gespeichert: GDAL liest einen Kopf über 16 KiB mit Lücken (§3.6, Nachfüllen). `file_mb` kam nur aus dem Cache; jetzt aus einer eigenen Probe |
| `etag` | `no head cached` | Folge von `head` |
| `tiles` | `RasterioIOError` | Mit großer Wahrscheinlichkeit der Vergleichsweg `vsicurl`: Fehler des Openers kämen als `KeyedReadFailed` mit Art. GDAL fragt die Größe einer Datei mit `HEAD`, die Signatur deckt nur `GET`; CDSE lehnt ab. Jetzt `CPL_VSIL_CURL_USE_HEAD=NO`, und ein Fehler bricht nur seine Zeile ab |
| `tps` | Polynom gegen TPS: Median 105,9 m, größter 869,8 m; Bau des VRT 8,4 ms | TPS greift (siehe unten) |
| `redirects` | 16 Antworten, 0 umgeleitet, 0 fremde Hosts | |
| `filter` | `UpstreamError` | Ohne Status nicht zu deuten; jetzt Status und Wort, mit Takt |
| `stretch` | p2/p50/p98 = 139/200/361 und 74/150/243 | Zwei Szenen, deutlich verschiedene Helligkeit |
| `parallel` | fast nur `403`, auch bei einer Anfrage allein; längste Zeit 151–1140 ms | Siehe unten |
| Log | rund 150 × `CPLE_NotSupported in warp options does not support option SRC_METHOD` | Siehe unten; jetzt je Schritt gezählt |

- **`403` in `parallel`:** Innerhalb einer Runde gehen alle Anfragen an dieselbe Datei, gleich groß, gleich signiert;
  nur Datum und Offset unterscheiden sich. Dass in derselben Runde einige `206` und andere `403` bekommen, spricht gegen
  einen Fehler unserer Signatur, die dann für alle gälte. Dass schon eine einzelne Anfrage `403` bekam, spricht gegen
  eine Grenze nur der Gleichzeitigkeit. Offen bleibt eine Grenze von CDSE für Rate oder Menge, die mit `403` antwortet.
  Der dritte Lauf zeigt den S3-Code jeder Antwort und die Gegenprobe nacheinander; erst dann wird entschieden.
- **`SRC_METHOD`:** rasterio 1.5 legt jede Option eines `WarpedVRT` in die Warp-Optionen und, wo GDAL sie als Option
  des Transformers kennt, zusätzlich dorthin (`rasterio/_warp.pyx`). GDAL prüft die Warp-Optionen und warnt; der
  Transformer nimmt `GCP_TPS`. Ein eigener Weg nur in die Transformer-Optionen fehlt in rasterio. Test
  `test_gcp_tps.py::test_the_spline_reaches_the_transformer_though_gdal_warns_about_the_warp_options`: mit der Option
  liegt jeder GCP auf seinem Pixel, ohne sie verfehlt das Polynom von GDAL. Dieselbe Warnung schreibt heute jede Kachel
  eines GCP-Eintrags ins Log des `tiler`, auch beim anonymen Sentinel-1 GRD; dazu H21.

### 9.2 Messblock, dritter Lauf (Otto, 21.12.2026 19:55, Stand `03102e97`)

| Schritt | Ergebnis | Befund und Folge |
|---|---|---|
| `check` | `invalid_key_id` | Ein frischer Key, eine einzelne Antwort `InvalidAccessKeyId` |
| `head`, `etag`, `tiles`, `tps`, `stretch` | fehlen | Folge von `check`: der Key wurde an diesen Anfragen abgelehnt |
| `parallel` | Mit **einem** frischen Key gemischt `206` und `403 InvalidAccessKeyId`: gleichzeitig 2 → 1/1, gleichzeitig 8 → 3/5; nacheinander 4 × `403` | Kein Fehler unserer Signatur (sonst `SignatureDoesNotMatch` und kein `206`) und keine Grenze der Gleichzeitigkeit (auch nacheinander) |
| `filter` | Query-Erweiterung mit `sat:orbit_state`: `400`; ohne Filter 50 Treffer | Seitdem CQL2 JSON (§9a) |

Lauf 2 zeigte dasselbe Bild mit einem 3 Minuten alten Key (die `403` aus §9.1 tragen dort noch keinen Code).
**Vermutung (Otto, zuerst):** CDSE verteilt `eodata` per DNS auf zwei Betreiber (CloudFerro, OTC), und ein neuer Key
ist dort nicht gleichzeitig bekannt. Ein gelöschter Key wirkt umgekehrt noch eine Weile nach (`SignatureDoesNotMatch`).

**Nachmessung (Otto, 21.12.2026):** DNS nennt für `eodata.dataspace.copernicus.eu` nur **eine** Adresse. Gezielt an diese
Adresse geschickt, bleibt das Ergebnis gemischt (1 von 5 Anfragen `206`). 15–20 Minuten nach dem Anlegen des Keys kamen
nur 0–3 von 10 Anfragen mit `206` zurück. Die Ursache liegt hinter dem Load Balancer von CDSE: verzögerte Verteilung
des Keys oder die zeitweise Störung, die im CDSE-Forum wiederholt gemeldet wird. Eine Anfrage an eine gewählte Adresse
hilft nicht; eine neue Verbindung je Versuch genügt (§3.11). Lauf 4 misst Otto, sobald der Key bei 10 von 10 Anfragen
`206` liefert.

**Ausbreitung (Otto, 22.12.2026):** Der Key vom 21.12. liefert seit 22.12. 17:38 bei 10 von 10 Anfragen `206`. Ein neuer
Key brauchte also zwischen 15 Minuten und etwa 21 Stunden, bis er überall galt; genauer ist es nicht gemessen. Die
24 Stunden für unbestätigte Keys (H23, §3.11) bleiben.

**Folgen:** Eine einzelne Antwort `InvalidAccessKeyId` sagt bei CDSE nicht sicher, dass ein Key ungültig ist. Davon
hängen ab: die Prüfung bei `PUT /keys` (H22), das Löschen gespeicherter Keys nach `adr/0034` §6.3 und M5-46 §4.2 (H23),
die Ablehnung an einer Kachel (§3.8, H24) und die Messung selbst (H25). Entschieden in §9a, Regeln in §3.11, gebaut
mit PR 2. PR 1 bleibt bei der Prüfung mit einer Antwort.

### 9.3 Messblock, vierter Lauf (Otto, 22.12.2026 17:44, Stand `7c11c9fb`)

Mit dem Key vom 21.12., der seit 17:38 bei 10 von 10 Anfragen `206` liefert (§9.2). Zwei Szenen (Datei 0, Datei 1).

| Schritt | Ergebnis | Befund und Folge |
|---|---|---|
| `check` | `valid` | |
| `head` | beide `206` mit ETag; 617,1 MB und 758,7 MB; 210 und 273 GCPs; 6 Übersichten; Kopf `found` in den ersten 17 042 bzw. 21 490 Bytes; gespeichert genau so viele | Nachfüllen (§3.6) wirkt: der Kopf liegt ganz im Cache |
| `etag` | richtiger ETag `206`, falscher `412 PreconditionFailed` | CDSE achtet `If-Match` (H8 = 1 bestätigt) |
| `tiles` | Tabelle unten | Opener kalt schneller als `/vsicurl/`; Warmwerte von `/vsicurl/` aus dem Cache (H29) |
| `tps` | Polynom gegen TPS: Median 105,9 m, größter 869,8 m; Bau des VRT 7,9 ms | wie Lauf 2; TPS greift bei jedem Zoom (H28, unten) |
| `redirects` | 312 Antworten, 0 umgeleitet, 0 fremde Hosts | M4: keine Weiterleitungen |
| `filter` | ohne Bedingung 50 Items; `sar:instrument_mode` IW, `sar:polarizations` VV, `sat:orbit_state` ascending, `sat:relative_orbit` 1..88: je 50 Items, alle 50 erfüllen die Bedingung | CQL2 JSON wirkt bei jedem Suchfilter |
| `stretch` | p2/p50/p98 = 139/200/361 und 74/150/243 | wie Lauf 2 |
| `parallel` | nacheinander je 4 × `206` (16 KiB: höchstens 196 ms; 4 MiB: höchstens 920 ms); gleichzeitig 1–8: alle `206`, längste Zeit 630, 1379, 1692, 2028, 5861, 4106, 4923, 5769 ms | M4: keine Ablehnung bis 8, ab der 5. Verbindung deutlich langsamer (H31) |
| `gdal_warnings` | nur `CPLE_NotSupported: SRC_METHOD in warp options`: 7 je Öffnen (`etag` 7, `head` und `stretch` je 14), `tiles` 1106 | 7 = die Datei und ihre 6 Übersichten (H28, unten) |

**Kacheln** (Anfragen / KiB / ms; `first` ist die erste Kachel einer Datei bei z5, kalt; sonst der Median von fünf):

| Datei, Zoom | `opener_cold` | `opener_head` | `vsicurl` |
|---|---|---|---|
| 0, z5 `first` | 3 / 150 / 894 | 3 / 150 / 471 | 3 / 144 / 5166 |
| 1, z5 `first` | 3 / 154 / 353 | 3 / 154 / 352 | 3 / 144 / 608 |
| 0, z5 | 3 / 150 / 517 | 1 / 118 / 375 | 0 / 0 / 244 |
| 0, z8 | 3 / 490 / 589 | 1 / 458 / 443 | 0 / 0 / 189 |
| 0, z10 | 6 / 4578 / 1025 | 3 / 4530 / 830 | 0 / 0 / 136 |
| 0, z12 | 3 / 2397 / 541 | 1 / 2365 / 398 | 0 / 0 / 88 |
| 0, z14 | 3 / 2379 / 468 | 1 / 2347 / 1149 | 0 / 0 / 53 |
| 1, z5 | 3 / 154 / 367 | 1 / 122 / 222 | 0 / 0 / 113 |
| 1, z8 | 3 / 154 / 370 | 1 / 122 / 224 | 0 / 0 / 113 |
| 1, z10 | 6 / 1760 / 902 | 3 / 1712 / 579 | 0 / 0 / 153 |
| 1, z12 | 5 / 4176 / 1177 | 2 / 4128 / 628 | 0 / 0 / 87 |
| 1, z14 | 4 / 4359 / 668 | 2 / 4327 / 544 | 0 / 0 / 99 |

- **Opener gegen `/vsicurl/`:** Kalt braucht der Opener gleich viele Anfragen wie `/vsicurl/` und ist schneller (894
  gegen 5166 ms, 353 gegen 608 ms). Mit Kopfcache spart er je Kachel zwei Anfragen (z5–z8: 3 → 1, z10: 6 → 3) und
  rund ein Drittel der Zeit. Die Regel aus §4.2 (`opener_head` mehr als doppelt so hoch wie `vsicurl`) greift nur bei
  den Warmwerten, und die sind nicht vergleichbar (H29). **Entscheidung (Otto, 22.12.2026):** Der Ausweg aus M5-46 G1
  (Option 2) entfällt; es bleibt beim Opener über `gateway` (§9a).
- **Bytes je Kachel:** ab z10 1,7–4,5 MiB, weil die Blöcke 1024 × 1024 groß sind. Benachbarte Kacheln lesen dieselben
  Blöcke neu; dazu H30.
- **Der Key:** in diesem Lauf keine einzige Ablehnung. Das gemischte Bild aus Lauf 2 und 3 war die Ausbreitung (§9.2).

**Beleg zu H28: TPS greift bei jedem Zoom.**
- **rasterio 1.5.2** (`rasterio/_warp.pyx`, Z. 1076–1083): Jede Option eines `WarpedVRT` geht in die Warp-Optionen.
  Mit GDAL ab 3.11 geht sie zusätzlich in die Optionen des Transformers, wenn GDAL sie dort kennt
  (`GDALGetGenImgProjTranformerOptionList`); `SRC_METHOD` gehört dazu. Unser VRT entsteht ohne Zielgitter und Größe
  (Fall 4, `auto_create_warped_vrt`) und bekommt diese Optionen des Transformers, also `GCP_TPS`. Danach prüft GDAL die
  Warp-Optionen und warnt, weil `SRC_METHOD` dort keine Option ist. Einen Weg nur zum Transformer bietet rasterio nicht.
- **Sieben Warnungen je Öffnen:** eine für die Datei und je eine für ihre 6 Übersichten. GDAL baut die Übersichten des
  entzerrten VRT mit denselben Optionen und einem Transformer, der vom ersten abgeleitet ist. Deshalb kommt die Warnung
  je Übersicht einmal, und jede Übersicht wird ebenfalls mit TPS entzerrt.
- **Neue Tests** (`test_gcp_tps.py::TestTheSplineHoldsOnEveryOverview`): eine synthetische Szene von 240 × 240 Pixeln mit
  40 Pixeln Krümmung und den Übersichten 2, 4 und 8. Geprüft wird jedes Pixel, nicht nur die GCPs, gegen die Lage seines
  Quellpixels, in Quellpixeln. Die Grenze ist 1,5 × die Pixel, die ein Bildpunkt abdeckt, plus 2.
  - Jede Übersicht des entzerrten VRT bleibt mit TPS in der Grenze (größte Abweichung 2,4 / 3,7 / 6,4 / 11,0 bei
    Faktor 1 / 2 / 4 / 8). Ohne `SRC_METHOD` liegt das Polynom von GDAL jedes Mal darüber (29,2 / 28,8 / 27,7 / 22,7).
  - Kacheln über den `CogReader` von z10 bis z16 bleiben in der Grenze (größte Abweichung 14,1 bei z10 bis 1,1 bei
    z16). Dieselben Kacheln ohne die Option liegen bei jedem Zoom darüber (9,7–22,9).
- Der Weg mit Key öffnet über denselben Code (`CogReader`, `_gcp_vrt_options`); dass seine Kachel der Kachel von der
  Platte gleicht, prüft `test_keyed_reader.py`. Zu korrigieren ist nichts, ein neuer Lauf ist nicht nötig. Ob die
  Warnung als Fehler gilt, regelt H28 = 1 (§9a): nur sie ist erlaubt, jede andere abgelehnte Option ist ein Fehler.

## 10. Quellen der Recherche

P\* (Quelltext der CDSE-Doku und Meldungen, gelesen 20.12.2026):
`https://raw.githubusercontent.com/eu-cdse/documentation/publish/APIs/STAC.qmd`, `…/APIs/S3.qmd`, `…/Quotas.qmd`,
`…/Data/Others/Sentinel1_COG.qmd`, `…/Data/SentinelMissions/Sentinel1.qmd`; `https://dataspace.copernicus.eu/node/517`
(COG_SAFE, 06.06.2023), `…/node/3126` (ein Bucket `eodata`, 02.04.2026), `…/node/2580` (keine doppelten Schrägstriche).

S (Suchtreffer): Forum von CDSE zu „collection sentinel1 grd no cog“ (4411), Umsetzung des Archivs (3471),
`InvalidAccessKeyId` (5287, 4747), „returns forbidden suddenly“ (200), `429` bei ListObjectsV2 (5393), WAF-Grenze (4857).
