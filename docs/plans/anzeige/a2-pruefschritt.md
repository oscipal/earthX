# A2 — Prüfschritt und Freigabe nach Regeln für den Weg „Anzeige“

- **Aufgabe:** A2 aus `docs/adr/0039-alles-anzeigbare-auf-die-karte.md` §8.4 und §10.2; Auftrag von Otto vom 29.11.2026.
- **Autonomiestufe:** B. Plan mit Fragen, danach Bau nach den Empfehlungen; Otto antwortet im PR.
- **Antworten (Otto, 30.11.2026):** F1–F7 = 1; zweiter Branch und Größe der PRs angenommen; Vorgaben für A3 zu
  Koordinatensystem und Ausdehnung in §7a.
- **Grundlage:** `adr/0039` (angenommen 28.11.2026), `docs/plans/anzeige/a1-stufe-anzeige.md` (§5), `adr/0033` §8.5 und §9,
  `docs/plans/m5/v6-warteschlange.md` §8 und §9, `docs/plans/m5/v2-profile.md` §6, `docs/plans/m5/m5-67-harvest-automatisch.md`
  (§4–§6, Linkprüfung und Freigabe nach Regeln als Vorbild), `scripts/harvest-cycle.ps1`, Entscheidungslog bis 29.11.2026.
- **Sichtbar wird mit A2 allein nichts.** Einen Anzeige-Block kann erst eine Probe anlegen, und die erste Probe (WMS, WMTS)
  bringt A3. A2 baut alles darum herum und zählt im Lauf, was mit A3 dran wäre (§7).

---

## 1. Befund im Code [P]

| Stelle | Heute | Folge für A2 |
|---|---|---|
| `catalog/display.py` | `DisplayKind`, `DisplayTier`, `display_grant`; `read_display_rules` liest genau `paid_offer` | der Leser nimmt die Regeln aus §8.4 dazu (§3) |
| `earthx_listed_display` (Migration 042) | Block mit `state`, `hidden_reason` (`check_failed`, `changed` schon vorgesehen), `approved_on`, `version` | A2 schreibt `state` und `approved_on`; Spalten bleiben |
| `catalog/display_store.py` | Schritt `display blocks` im `catalog-load` (Stufe, Grabstein, Ablösung); `LISTED_DISPLAY` liest nur `published` | ein Schritt mehr: Freigabedateien, Wechsel (§6) |
| `discovery/queue.py` | `DisplayWay` liest `Context.display_forms` (leer), Weg zwischen voll und gelistet | Formen kommen aus den Profilen (§4) |
| `discovery/queue.decide()` | Stopps des vollen Wegs und der Kandidaten-Datei (Lizenzblock, Probe, Konto) | passt nicht auf gelistete Zeilen aus Postgres (§4.2) |
| `discovery/steering.py` | `way: display` abgelehnt „bis A2“ | wird erlaubt (§4.3) |
| `catalog/profiles.py` | ein Unterordner unter `profiles/` ist ein Fehler mit Hinweis auf `adr/0039` | `display/` wird gelesen (§5) |
| `discovery/linkcheck.py`, `catalog/link_checks.py` | je Eintrag eine Zeile Ergebnis, Schutz je Host und Muster, Rotation nach `recheck_days` | Vorbild für Ergebnis, Schutz und Nachprüfung (§3, §6) |
| `discovery/cycle.py` `decide` | Freigabe eines Stapels nach `approval_rules.yaml`, Stichprobe mit `check` | Vorbild für die Freigabedatei der Anzeige (§6) |
| `catalog/listed_store.py` | Sperre `host` in `blocked.yaml` trifft nur `link_host` des Eintrags | der Host des Dienstes muss eigens geprüft werden (§6.4) |
| `.importlinter` | `discovery` darf `readers` und `access` nicht | die Prüfung kann den Reader von A3 nicht aufrufen (§2, F1) |
| `backend/requirements.txt` | `rasterio` (GDAL mit PNG, JPEG, WEBP), `numpy`; kein Pillow | Kacheln dekodieren ohne neue Abhängigkeit |

## 2. Wege der Prüfung und Modulgrenzen (F1)

`adr/0039` §8.4: „Die Prüfung läuft über dieselben Wege, die später der Browser nutzt (Reader, `access`, `gateway`).“
`discovery` darf `readers` und `access` aber nicht importieren (`architekturplan.md` 3.1). Vorschlag ohne neue Importregel:

| Teil | Ort | Wer nutzt es |
|---|---|---|
| Kachelwahl: Zoom, Mitte, zwei Ecken, Stelle außerhalb, 3 × 3 der Stichprobe | `catalog/display_tiles.py`, rein | Prüfschritt |
| **Anfrage je Form:** aus Block und `z/x/y` die Adresse der Kachel bzw. Legende | `catalog/display_tiles.py`, Verzeichnis `TILE_REQUESTS` je `DisplayKind`; A2 leer, A3 hängt WMS und WMTS ein | Prüfschritt; mit A3 `access` für die Route |
| **Annahme der Antwort:** Status `200`, Bildtyp laut Kopf und Signatur, höchstens 2 MB | `catalog/display_tiles.py`, rein | Prüfschritt; mit A3 `access`, bevor ein Bild an `api` geht |
| Abruf | `gateway` (Takt, `robots.txt`, Unterbrecher) | Prüfschritt direkt; mit A3 `readers/mapimage.py` |
| Bildprüfung: dekodieren, deckend, Farben, Streuung, bytegleich | `discovery/display_check.py` | nur der Prüfschritt (Verifikation, `architekturplan.md` 3.1) |
| Probe je Profil (Capabilities usw.) | `discovery/display_probe.py`, Verzeichnis `PROBES` je Profil; A2 leer | Prüfschritt; A3 hängt `map-wms`, `map-wmts` ein, A4 und A6 die übrigen |

Damit nutzen Prüfung und Route dieselbe Adresse, dieselbe Annahme und denselben `gateway`; nur die dünne Hülle in `readers` ist
zweimal da. **A3 hängt nur ein:** einen Eintrag in `TILE_REQUESTS` und einen in `PROBES`, sonst nichts am Prüfschritt.

## 3. Regeln in `display_rules.yaml`

Strenger Leser wie heute (genau diese Schlüssel, jeder seiner Art). Werte aus `adr/0039` §8.3–§8.4 [A]:

| Schlüssel | Wert | Herkunft |
|---|---|---|
| `paid_offer` | `false` | A1 |
| `budget_minutes` | 60 | Zeit des Prüfschritts je Lauf; Rest im nächsten Lauf (wie Linkprüfung) |
| `tile_size` | 256 | §4.2 |
| `max_tile_bytes`, `max_legend_bytes` | 2 MB, 1 MB | §4.2, §8.4 |
| `min_cover_share` | 0,005 | „mindestens 0,5 % deckende Pixel in mindestens einer der 3 Kacheln“ |
| `outside_max_cover_share`, `outside_min_degrees` | 0,005; 10 | „richtige Lage“ |
| `min_colours`, `min_spread` | 2; 2,0 | „nicht einfarbig“ (F6) |
| `guard_min_checked`, `guard_failed_share` | 20; 0,25 | Schutz je Host und Profil (Regel 2) |
| `max_new_per_source` | 5000 | Regel 3 |
| `sample_random`, `sample_targeted`, `sample_max_failed` | 15; 15; 1 | Stichprobe und Regel 4 |
| `retry_days`, `max_attempts` | 7; 3 | Wartefrist der Notizen (§8.3, Abbruchregel 17) |
| `recheck_days` | 30 | rotierende Nachprüfung |

Die Mengen je Lauf (2 000 Kartendienste, 200 Vektor, 50 Raster) stehen je Profil (§5), weil sie an der Form hängen.

## 4. Warteschlange

### 4.1 Eingang

Eingang sind gelistete Einträge aus Postgres, nicht die Kandidaten-Dateien: `state = 'published'`, Anzeige-Stufe aus
`license_ref` und `display_rules.yaml` (A1, `grant_of_ref`), mindestens eine Ressource aus `earthx:distributions`, die ein
Anzeige-Profil erkennt und die Stufe zulässt (K5 nur Kartenbilder). Erkannt wird wie in der Zählung (Anhang A): Format,
dann Medientyp, dann Adresse (`service=wms`). Die Adresse wird nur gelesen, nie ausgegeben. Die Stufe folgt der
Lizenz des Eintrags (`license_ref`, bei mehreren die engste). Dass für ein Kartenbild die Lizenz des Dienstes
entscheiden soll (offener Punkt aus A2a, F8 = 1, #468), setzt eine Lizenz je Ressource voraus und ist nicht Teil von A2.

**Abzug:** Eintrag mit Block in unveränderter Fassung und Prüfung jünger als `recheck_days`; Notiz innerhalb von
`retry_days` oder schon `max_attempts` Versuche ohne neue Fassung; Sperre in `blocked.yaml` (alle Bereiche, schon vor dem
nächsten `catalog-load`; `host` für den Host der Ressource); `onboarding.yaml` mit `hold` oder `way: listed`. Eine Kandidaten-Datei des vollen Wegs ist
kein Abzug: Solange der volle Weg nicht greift, zeigt die Anzeige das Bild; der volle Eintrag löst die gelistete Zeile und
mit ihr den Block ab (A1, V6 §9 Punkt 3).

**Stopps, die aus den Daten folgen (Abbruchregeln ohne Probe):** 1 Lizenz (schon A1), 2 Ressource nur über `http`, mit
Nutzer oder Passwort in der Adresse, mit einem Schlüssel in der Abfrage (`token`, `apikey` …) oder `account` ≠ `none`,
12 Format mit proprietärem SDK (ECW, MrSID), 16 Profil ohne eingehängte Probe („kommt mit A3“). Nach `max_attempts`
Notizen oder Fehlschlägen bleibt ein Eintrag draußen (Regel 17: „nur noch mit neuer Fassung“, die erst eine Probe
erkennen könnte); `pin` holt ihn zurück.
Die übrigen Regeln (3–11, 13–15, 17) entstehen erst bei Probe und Prüfung und werden als Notiz mit Grund gespeichert (§6.1).

**Reihenfolge:** `pin`, dann Kosten der Form (Kartenbild, Vektor-Datei, Raster, Vektor-Dienst), dann Kategorien im
Wechsel, dann älteste Freigabe des Eintrags (`approved_on`). Je Profil höchstens seine Menge je Lauf.

### 4.2 Warum ein eigener Lader statt `decide()`

V6 §8 sah „derselbe `QueueEntry`“ vor. `decide()` prüft aber Lizenzblock, Probe und Regel der Kandidaten-Datei
(`_licence_stops`, `_legal_stops`); eine gelistete Zeile hat diese Felder nicht und würde immer gehalten. Deshalb:
`discovery/display_queue.py` liest die Zeilen und nutzt aus `queue.py` dieselben Bausteine (Stufe, Formen der Profile,
Kosten, Kategorien im Wechsel, Steuerung). `DisplayWay` für Kandidaten-Dateien bekommt seine Formen aus denselben
Profilen. Kern und Ausgabe von `queue.py` bleiben.

### 4.3 Steuerung

`way: display` in `onboarding.yaml` wird erlaubt (A1 F4: „bis A2 abgelehnt“). Bei einem Kandidaten des vollen Wegs zwingt
er den Weg „Anzeige“. In der Warteschlange aus Postgres gelten `pin`, `hold` und `way: listed`.

## 5. Profile je Form unter `profiles/display/`

Sechs Dateien nach `adr/0039` §8.2, gelesen von `catalog/display_profiles.py` (strenger Leser). Wie alle Profile nicht im
Image: Der Dienst `harvest-display` liest sie aus dem Checkout (§8). `catalog/profiles.py` überspringt den Ordner
`display/` statt ihn abzulehnen (V2 §6).

```yaml
profile: map-wms
way: display
kind: map_wms
cost: 0
per_run: 2000
probe_from: A3            # die Aufgabe, die die Probe einhängt; ohne Probe nur erkennen und zählen
recognizes:
  formats: [WMS, WMSSRVC, OGCWMS]
  media_types: [application/vnd.ogc.wms_xml]
  services: [wms]         # ?service=WMS in der Adresse
probe:
  max_bytes: 2097152
```

Weitere Schlüssel unter `recognizes`: `extensions` (Endung der Adresse) und `sniffed` (Format aus den ersten Bytes einer
Kandidaten-Datei, `discovery/probe.py`); auf oberster Ebene `proprietary` (erkannt, nie gezeigt: Regel 12). Ein Wert steht
in höchstens einem Profil. Wie in der Zählung entscheidet das Format vor der Adresse: Eine WFS-Ressource mit Format `GML`
gilt als `vector-file`.

| Profil | `kind` | Kosten | je Lauf | Probe von |
|---|---|---|---|---|
| `map-wms` | `map_wms` | 0 | 2000 | A3 |
| `map-wmts` | `map_wmts` | 0 | 2000 | A3 |
| `map-ogcapi` | `map_ogcapi` | 0 | 2000 | A9 (ruht) |
| `vector-file` | `vector` | 1 | 200 | A4 |
| `raster-file` | `raster` | 2 | 50 | A6 |
| `vector-service` | `vector` | 3 | 200 | A4 |

Der Vergleich Block gegen Profil aus V2 §6 („dieselbe Funktion prüft jeden Anzeige-Block“) folgt mit der ersten Probe (A3):
erst dann gibt es Felder eines Blocks, die ein Profil vorgibt.

## 6. Prüfschritt `harvest-display`

### 6.1 Ergebnis je Eintrag: Tabelle `earthx_display_check` (Migration 043, F2)

Eine Zeile je gelistetem Eintrag mit dem letzten Ergebnis, Vorbild `earthx_link_check`; additiv, mit Rückweg unter
`migrations/down/` (Regel aus A1 F3).

| Spalte | Inhalt |
|---|---|
| `dataset_id` | Fremdschlüssel, `ON DELETE CASCADE` |
| `profile`, `host` | Profil und Host der geprüften Ressource (für Schutz und Laufdateien; Host ist keine Kennung eines Eintrags) |
| `version` | Fassung des Blocks, die geprüft wurde; leer bei einer Notiz ohne Block |
| `outcome`, `reason` | `passed`, `failed`, `noted` (Abbruchregel ohne Block), `unchecked` (keine Antwort, `429`, `5xx`, `robots`); Grund als Code |
| `attempts` | Versuche ohne neue Fassung (Abbruchregel 17) |
| `deep` | in der Stichprobe tiefer geprüft, mit Ergebnis `deep_outcome` |
| `guarded` | vom Schutz je Host oder Profil erfasst |
| `batch` | Stamm der Freigabedatei, in deren Stapel der Block kam |
| `license_ref`, `publisher` | Stand bei der Prüfung, für die Erkennung eines Wechsels (§6.5) |
| `margin` | kleinster Abstand zu einer Schwelle (für „knapp bestanden“ der Stichprobe) |
| `checked_at` | Zeit der Prüfung |

### 6.2 Ablauf eines Laufs

```mermaid
flowchart LR
  Q[Warteschlange 4.1] --> P[Probe je Profil, PROBES]
  P -->|Abbruchregel| N[noted, Grund]
  P -->|Block| B[earthx_listed_display, display_review]
  B --> C[Prüfung 6.3]
  R[Nachprüfung: sichtbar und älter als recheck_days] --> C
  C --> G[Schutz je Host und Profil]
  G --> S[Stichprobe 30, tiefer]
  S --> F[Freigabedatei nach Regeln]
  G --> H[Nachprüfung: verbergen bzw. zurückholen]
```

1. Warteschlange (§4) bis zur Menge je Profil, dazu die fälligen Nachprüfungen. Ohne eingehängte Probe bleibt es beim Zählen.
2. Probe über `gateway` mit Vorgabewerten für neue Hosts (2 Verbindungen, 1 s Abstand; F10): Block in `display_review`
   oder Notiz `noted` mit Grund.
3. Prüfung jedes Blocks (§6.3) bis `budget_minutes`; Ergebnis in `earthx_display_check`.
4. Schutz (Regel 2): je Host und je Profil mit mindestens `guard_min_checked` Ergebnissen dieses Laufs und mindestens
   `guard_failed_share` durchgefallen bzw. ohne Antwort: alle Ergebnisse dort `guarded`. Ein geschütztes Ergebnis gibt
   nichts frei und verbirgt nichts.
5. Nachprüfung: ein sichtbarer Block, der durchfällt und nicht geschützt ist, wird `display_hidden` mit `check_failed`; ein so
   verborgener Block, der besteht, wird wieder `display_visible`. Direkt in Postgres wie bei der Linkprüfung, ohne Datei.
6. Stapel, Stichprobe und Freigabedatei (§6.4).
7. Zahlen für die Laufdateien (§8); ins Log nur Zahlen je Profil, Grund und Host, nie eine Kennung, ein Titel oder eine
   Adresse.

### 6.3 Prüfung eines Blocks (Kartenbild; `adr/0039` §8.4)

- **Ausdehnung:** Fußabdruck des Eintrags bei `extent_basis` `source` oder `place`; sonst die Ausdehnung des Blocks
  (Capabilities), die die Regionen des Eintrags schneiden muss; fehlt beides oder schneiden sie sich nicht: Notiz
  `no_extent` (F11 = 1 des ADR).
- **Kacheln:** Zoom, bei dem die Ausdehnung 2–4 Kacheln breit ist, begrenzt auf `min_zoom`/`max_zoom` des Blocks; Kacheln
  an Mitte, Südwest- und Nordost-Ecke. Außerhalb: Gegenpunkt der Mitte bzw., falls der in der Ausdehnung liegt, eine Stelle
  mindestens `outside_min_degrees` außerhalb; gibt es keine (fast weltweite Ausdehnung): Notiz `no_outside` (Regel 14).
- **Gültig:** Annahme nach §2 und dekodierbar, Größe wie angefragt (`invalid_tile`).
- **Nicht leer:** in mindestens einer Kachel mindestens `min_cover_share` deckende Pixel (`empty`).
- **Nicht einfarbig:** über die drei Kacheln mindestens `min_colours` Farben und Streuung der Helligkeit ≥ `min_spread`
  (`monochrome`; F6).
- **Lage:** Kachel außerhalb deckt unter `outside_max_cover_share` (`outside_not_empty`). Antwortet die Quelle dort mit
  einem Fehler oder keinem Bild, gilt das als leer. Ein Dienst, der außerhalb deckend malt (z. B. weiße Kacheln eines
  Orthofotos), fällt damit durch; das ist der Wortlaut von §8.4 („Alpha > 0“). Ausdehnungen über die Datumsgrenze
  (West > Ost) werden dort geprüft, wo sie liegen; gibt der Block keine Zoomstufe her, in der die Kachel außerhalb die
  Ausdehnung verlässt, ist es `no_outside`.
- **Regel 14, zweiter Teil** (Ausdehnung der Kacheln mehr als das Zehnfache der des Eintrags): Die Ausdehnung der Quelle
  kennt erst die Probe; A3 setzt die Notiz `extent_mismatch` in seiner Probe.
- **Bytegleich:** sind die drei Kacheln und die Kachel außerhalb bytegleich: durchgefallen (`identical`).
- **Legende** (wenn der Block eine Adresse hat): Bild, gültig, höchstens `max_legend_bytes`; sonst ohne Legende, kein Fehler.
- **Tiefer (Stichprobe):** dazu je 3 × 3 Kacheln um die Mitte in zwei weiteren Zoomstufen (+1, +2, höchstens
  `max_zoom`) mit denselben Prüfungen, und die Kachel außerhalb auf der höchsten Stufe.
- Vektor und Raster: das Verzeichnis `VERDICTS` je `DisplayKind` nimmt ihre Prüfung mit A4 bzw. A6 auf; Raster-Kacheln
  aus dem eigenen Tiler sind PNG mit Alpha und nutzen dieselbe Bildprüfung.

### 6.4 Stapel und Freigabe nach Regeln (F3, F4)

- **Stapel:** Blöcke `display_review`, deren Prüfung dieses Laufs bestand und nicht geschützt ist, Eintrag `published` mit
  Stufe, Host nicht gesperrt, nicht in einem zurückgenommenen Stapel ohne neue Fassung.
- **Stichprobe:** 15 zufällig (Saat aus dem Tag), 15 gezielt: neue Hosts (ohne sichtbaren Block), neue Profile, kleinster
  `margin`. Tiefer geprüft (§6.3).
- **Regeln** (Wortlaut `adr/0039` §8.4): mehr als `max_new_per_source` Blöcke einer Quelle; mehr als `sample_max_failed`
  der Stichprobe durchgefallen; kein Block übrig. Trifft eine zu: `pending` mit Grund. Sonst `approved`,
  `decided_by: rules`.
- **Datei** `backend/catalog/approvals/display/<Tag>-<n>.yaml`: `created_on`, `entries`, `sources` (Zahl je Quelle),
  `fingerprint` (SHA-256 über die sortierten Paare Eintrag und Fassung des Stapels), `decision`, `decided_on`, `decided_by`,
  `revoked_on`, `sample` (je Eintrag `dataset_id`, `profile`, `why` `random`/`new_host`/`new_profile`/`narrow`, `check`).
  Keine Adresse, kein Titel; die Liste der Einträge steht in Postgres (`batch`).
- **Probelauf (F4):** Solange unter `approvals/display/` keine Datei liegt, bleibt der Stapel `pending` mit dem Vermerk, was
  die Regeln täten.
- **Nie automatisch:** `rejected`, `revoked_on`, `blocked.yaml`. Blöcke eines abgelehnten oder zurückgenommenen Stapels
  prüft und stapelt kein Lauf von selbst neu. Blöcke einer `pending`-Datei (außer der des Probelaufs) warten
  `retry_days`, damit Otto die Datei in dieser Zeit von Hand freigeben kann; danach prüft und stapelt sie ein Lauf neu.
- **Stand des Stapels:** Mit der Aufnahme in den Stapel hält `earthx_display_check` Lizenz und Herausgeber des Eintrags
  fest; gegen diesen Stand erkennt `catalog-load` einen Wechsel, auch an einem nach der Nachprüfung verborgenen Block.
  Ein geschütztes Ergebnis gibt nichts frei und zählt nicht als Versuch.

### 6.5 `catalog-load` (Schritt `display blocks`)

Nach der Stufe aus A1, in derselben Transaktion:

1. **Freigabe:** je Datei `approved` ohne `revoked_on`, deren Fingerabdruck dem Stapel in Postgres gleicht: Blöcke des
   Stapels in `display_review` mit unveränderter Fassung, Eintrag `published` und Stufe → `display_visible`,
   `approved_on` = `decided_on`. Ein abweichender Fingerabdruck gibt nichts frei.
2. **Rücknahme:** Datei mit `revoked_on`: ihre Blöcke → `display_review`, `approved_on` leer.
3. **Wechsel** (`adr/0039` §8.4, `adr/0033` §11): weicht `license_ref` oder `publisher` des Eintrags vom Stand bei der Prüfung
   ab, wird ein sichtbarer Block `display_hidden` mit `changed`; er kommt mit der nächsten bestandenen Prüfung und Freigabe
   zurück. Ein Wechsel des Hosts ist eine neue Fassung aus der Probe und braucht ebenso eine neue Freigabe.

### 6.6 Zustand des Eintrags (A1 §5)

`catalog/display_store.py` bekommt eine Abfrage `SERVABLE`, die **jede** Stelle nutzt, die einen Block nach außen gibt:
Freigabe (§6.5), Allowlist der Anzeige-Routen und mit A3 die Kachel- und Legendenroute. Ein Block ist nur dann bedienbar,
wenn zugleich gilt:

- Block `display_visible` mit Stufe und `approved_on`;
- Eintrag `published` (nicht `link_hidden`, `in_review`, `needs_rule`, `blocked`, Grabstein, abgelöst);
- Eintrag mit `license_ref`, deren Stufe **jetzt** aus `terms.yaml` und `display_rules.yaml` die Art erlaubt (also K4 nicht bei
  `paid_offer: true`, auch vor dem nächsten `catalog-load`);
- Host des Blocks nicht in `blocked.yaml` (Bereich `host`).

`display_hosts(conn, rules, terms, blocked)` gibt die Hosts dieser Blöcke für die Allowlist von `gateway` (`adr/0039` §8.6),
`servable_block(conn, dataset_id, …)` den Block für die Route von A3.

## 7. Was A2 ohne A3 prüfen kann

| Teil | ohne A3 | mit A3 |
|---|---|---|
| Profile, Erkennen der Formen, Warteschlange, Stopps 1, 2, 12, 16 | **läuft im Lauf**, Zahlen je Profil und Klasse in den Laufdateien | dieselben |
| Regeln, Leser, Migration 043 mit Rückweg | läuft | — |
| Kachelwahl, Annahme, Bildprüfung, bytegleich, Stichprobe, Schutz, Freigabedatei, `catalog-load`, Nachprüfung, `SERVABLE`, Allowlist | **gebaut und mit synthetischen Kacheln getestet**; im Lauf ohne Block ohne Wirkung | wirkt auf echte Blöcke |
| Probe der Kartendienste, Anfrage je Form, Zahl ohne EPSG:3857 (A11) | — | A3 hängt `PROBES` und `TILE_REQUESTS` ein |

Der erste Lauf nach A2 zeigt also nur: wie viele Einträge je Profil und Klasse dran wären, und wie viele an Stopp 2 und 12
scheitern. Die Allowlist ist leer.

**Trockenlauf bei Otto (30.11.2026, Befehl aus §9) [M]:** erkannt 16 922 `map-wms`, 52 `map-wmts`, 10 252 `vector-file`,
6 951 `vector-service`, 564 `raster-file`; alle mit Stopp 16 (`display_probe`), dazu 9 `vector-file` mit Stopp
`display_form` (K5 ohne Kartenbild); kein Block, kein Stapel. Die 16 922 Kartendienste passen zu den 16 985 aus A2a
(`adr/0039` §10.1, Nachtrag).

## 7a. Vorgaben für A3 (Otto, 30.11.2026)

**Wie die Kachelwahl heute mit dem Koordinatensystem umgeht:** Sie rechnet immer in Web Mercator (EPSG:3857, `z/x/y`) aus
einer Ausdehnung in Grad und kennt das Koordinatensystem des Dienstes nicht. Ein Dienst ohne EPSG:3857 bekommt deshalb nie
einen Block: Schon seine Probe endet mit der Notiz `no_3857` (Abbruchregel 4).

1. **Koordinatensystem aus den Capabilities:** zuerst EPSG:3857 (bzw. `GoogleMapsCompatible`/`WebMercatorQuad`), sonst
   eines, das wir sicher nach EPSG:3857 umrechnen können, sonst kein Bild (Notiz `no_3857`).
2. **Ausdehnung aus den Capabilities**, wenn sie in CKAN fehlt oder abweicht.

**Was A3 dazu im Plan klären muss:**

- **Umprojektion ist Bearbeitung** (B11, `adr/0039` §4.1 und §7.1). Für K5 (`display_unmodified`, F9 = 1) bleibt es daher
  bei EPSG:3857. `adr/0039` §4.1 sieht die Umprojektion (K-c) „höchstens für K1/K2 und später“ vor (A11). Zu klären ist,
  ob Vorgabe 1 die Aufgabe A11 in A3 vorzieht und ob sie für K3/K4 gilt.
- **„Sicher umrechnen“:** welche Koordinatensysteme dazugehören (z. B. eine feste Liste mit Transformation nach PROJ ohne
  fehlende Gitter) und wo umgerechnet wird. Kachelwahl und Annahme bleiben in EPSG:3857; die Anfrage im Koordinatensystem
  des Dienstes baut der Eintrag in `TILE_REQUESTS`.
- **„Abweicht“:** ab wann die Ausdehnung von CKAN als abweichend gilt, und wie sich das zur Abbruchregel 14 verhält
  („widerspricht grob, mehr als das Zehnfache“ → bleibt gelistet). Umgesetzt wird es in `catalog/display_tiles.py`
  `check_bounds`. Heute nimmt sie den eigenen Fußabdruck vor der Ausdehnung der Capabilities.

## 8. Lauf: `harvest-cycle.ps1`, Compose, Laufdateien

- Neuer Dienst `harvest-display` (Profil `harvest`) mit `python -m earthx.discovery.display_run`; liest `display_rules.yaml`,
  `profiles/display/`, `onboarding.yaml`, `blocked.yaml` aus dem Checkout, schreibt `approvals/display/` und `/run/display.json`.
- In `harvest-cycle.ps1` Schritt `Anzeige` nach der Linkprüfung (`adr/0039` §8.1). Scheitert er, geht der Lauf weiter, mit
  `anzeige-fehler.txt` wie bei der Linkprüfung; nichts wird sichtbar. Die Datei kommt mit dem Commit der übrigen
  Freigabedateien in den Lauf-PR; der Schritt `decide` der gelisteten Freigaben lässt sie aus. Im ersten Harvest-Lauf
  überhaupt (Probelauf von M5-67) läuft der Schritt mit `--dry-run`.
- Laufdateien und Lauf-Bericht: nur Zahlen je Quelle, Profil und Grund; was seit dem letzten Lauf sichtbar wurde und was
  verborgen ist; neue Hosts mit Zahl der Einträge (`adr/0039` §8.6). Geschützte Hosts und Profile oben in
  `docs/harvest/befunde.md`.
- `docs/onboarding-lauf.md` liest `summary.go` weiter; die Warteschlange der Anzeige ist nicht Teil des täglichen
  Onboarding-Laufs, nur des Harvest-Laufs.

## 9. Befehle für Otto (Windows PowerShell 5.1, aus dem Wurzelverzeichnis auf dem PR-Branch)

Echte Quellen nur bei Otto, nie aus der Sitzung. Ausgaben nach `..\earthx-ausgaben\a2\`. Ohne A3 ruft der Schritt keine
Quelle ab; er liest Postgres und zählt.

```powershell
New-Item -ItemType Directory -Force ..\earthx-ausgaben\a2 | Out-Null
docker compose up -d --build postgres catalog-load
docker compose --profile harvest build harvest-display
$out = (Resolve-Path ..\earthx-ausgaben\a2).Path
docker compose --profile harvest run --rm -v "${out}:/run" harvest-display --dry-run --json /run/display.json *> "$out\display.txt"
Get-Content "$out\display.txt" -Tail 40
```

`--dry-run` schreibt nichts in Postgres und keine Freigabedatei. Erwartet: je Profil die Zahl der Einträge, die dran wären
(vergleichbar mit `wege.csv` aus Anhang A für `visible`), Stopps 2 und 12, Probe „kommt mit A3“; null Blöcke.

## 10. Tests

- Regeln: jeder Schlüssel fehlt, fremd, falsch getypt, außerhalb des Bereichs; leere Datei.
- Profile: Leser (Schlüssel, `way`, doppelte Form, unbekannte `kind`), `profiles.py` überspringt `display/`; Erkennen nach
  Format, Medientyp, `service=`; nichts erkannt; K5 nur Kartenbild.
- Kachelwahl: Ausdehnung klein/groß/über die Datumsgrenze, Zoomgrenzen, Gegenpunkt in der Ausdehnung, weltweit ohne Stelle.
- Annahme: Status ≠ 200, Typ falsch, Signatur passt nicht zum Typ, zu groß, XML-Fehlermeldung als `image/png`.
- Bildprüfung mit synthetischen PNG/JPEG/WebP aus `rasterio`: leer, eine Farbe, eine Farbe auf transparentem Grund (F6),
  Fehlerbild mit Text an jeder Stelle (bytegleich), außerhalb gedeckt, falsche Größe, nicht dekodierbar.
- Warteschlange: Eingang nur `published` mit Stufe, Abzug (Block, Frist, `max_attempts`, Sperre aller Bereiche, `hold`,
  `way: listed`, Kandidaten-Datei), Stopps 2/12/16, Reihenfolge, Menge je Profil.
- Store (Integration, zurückgerollte Verbindung): Migration hin/zurück/hin; Schutz je Host und Profil; Nachprüfung verbirgt
  und holt zurück, geschützt nicht; Freigabe mit gleichem und anderem Fingerabdruck; Rücknahme; Wechsel `changed`;
  `SERVABLE` für jeden Zustand des Eintrags, ohne Lizenz, K4 bei beiden Stellungen von `paid_offer`, gesperrter Host.
- Lauf: synthetische Probe und Abruf über `tests/fixtures`, Probelauf, Stapel mit Stichprobe, Regeln greifen, `--dry-run`.
- Laufen lassen: Tests von `catalog` und `discovery` und die Integration von `catalog-load`, `test_module_boundaries.py`,
  `test_migrations_stay_unchanged.py`, ruff, lint-imports. Kein Frontend.

## 11. Schnitt in zwei Draft-PRs

`adr/0039` schätzt 2–3 PRs; Otto erlaubt höchstens zwei. Beide liegen über dem Richtwert von 400 Zeilen (Tests
eingerechnet); die Abweichung steht im PR.

1. **PR 1 — Grundlagen:** Plan; Regeln; Profile mit Leser; Migration 043 mit Rückweg; Kachelwahl, Annahme, Verzeichnisse;
   Bildprüfung; Warteschlange aus Postgres; `way: display`.
2. **PR 2 — Lauf und Freigabe:** `display_run` (Probe-Hook, Prüfung, Schutz, Nachprüfung, Stichprobe, Freigabedatei);
   `catalog-load` mit Freigabe, Rücknahme, Wechsel; `SERVABLE` und Allowlist; Compose, `harvest-cycle.ps1`, Laufdateien;
   README der Freigaben; Entscheidungslog.

## 12. Fragen an Otto

**F1 — Wege der Prüfung bei den Modulgrenzen (§2)?**
1. Prüfschritt in `discovery`; Anfrage je Form und Annahme der Antwort als reine Funktionen in `catalog`, die A3 auch für die
   Route nutzt; Abruf über `gateway`; nur die Hülle `readers/mapimage.py` ist zweimal da; keine Importregel ändert sich
   **(Empfehlung)**
2. Prüfschritt als Befehl in `api`, der `discovery` und `access` zusammensetzt und genau den Reader von A3 aufruft
3. Importregel lockern (`discovery` darf `readers`); braucht deine Entscheidung nach `CLAUDE.md`

**F2 — Wo steht das Ergebnis der Prüfung (§6.1)?**
1. Eigene Tabelle `earthx_display_check`, eine Zeile je Eintrag, Vorbild `earthx_link_check`; nimmt auch Notizen ohne Block
   auf **(Empfehlung)**
2. Spalten in `earthx_listed_display` (dann keine Notiz für Einträge, deren Probe scheitert)

**F3 — Form der Freigabedatei (§6.4)?**
1. Eine Datei je Lauf `approvals/display/<Tag>-<n>.yaml` mit Zahl, Fingerabdruck und Stichprobe; die Einträge des Stapels
   stehen in Postgres **(Empfehlung)**
2. Datei mit allen Einträgen des Stapels (bis rund 2 250 Zeilen je Lauf im Git)

**F4 — Probelauf (§6.4)?**
1. Ja: Bis die erste Datei unter `approvals/display/` liegt, bleibt der Stapel `pending` und zeigt, was die Regeln täten
   **(Empfehlung)**
2. Nein, der erste Stapel wird gleich nach Regeln entschieden

**F5 — Profile vor ihrer Probe (§5, §7)?**
1. Alle sechs Profile jetzt; ohne eingehängte Probe erkennen und zählen sie nur (Stopp 16, „kommt mit A3/A4/A6/A9“), ohne
   Versuch und ohne Notiz **(Empfehlung)**
2. Nur Profile mit Probe; die anderen kommen mit ihrer Aufgabe, ohne Zahlen vorab

**F6 — „Nicht einfarbig“ (§6.3)?**
1. Farben über alle Pixel gezählt, ganz transparente als eine Farbe; Streuung der Helligkeit nach Abdecken auf Weiß. Eine
   Ebene in einer Farbe auf transparentem Grund (Grenzen, Gewässer) besteht; ein einfarbiges Fehlerbild fällt durch,
   eines mit Text fängt „bytegleich“ bzw. „Lage“ **(Empfehlung)**
2. Wörtlich nur unter den deckenden Pixeln: einfarbige Ebenen auf transparentem Grund fallen durch

**F7 — Regel 3 (5 000 je Quelle) neben den Mengen je Lauf?**
1. Bleibt als Sicherung, obwohl die Mengen je Lauf (2 000 + 200 + 50) sie heute nicht erreichen; trifft sie zu, wartet der
   ganze Stapel **(Empfehlung)**
2. Streichen

**Antworten (Otto, 30.11.2026):** F1–F7 jeweils Option 1.

## 13. Umsetzung

Commits je PR in der Reihenfolge von §11, je Commit eine Sache; je PR eine Zeile im Entscheidungslog; die Antworten
trägt die nächste Sitzung nach.

- **PR 1** ([#470](https://github.com/oscipal/earthX/pull/470)): wie §11; nach dem Review (Unteragent `reviewer`)
  korrigiert: Ausdehnungen über die Datumsgrenze, Kachel außerhalb bei grobem `max_zoom` (`no_outside`), transparente
  Farbe eines PNG (tRNS) als Alpha, alle Bereiche von `blocked.yaml` und Schlüssel in der Adresse in der
  Warteschlange, Regel 17 wörtlich (danach nur `pin`), Typen des Abrufs in `discovery/display_fetch.py`.
- **PR 2** ([#471](https://github.com/oscipal/earthX/pull/471)): `catalog/display_approvals.py` (Freigabedatei), `catalog/display_checks.py` (Ergebnis, Schutz,
  Nachprüfung, Stapel, Freigabe und Wechsel im `catalog-load`, `servable_blocks` und `display_hosts` mit dem Zustand des
  Eintrags), `discovery/display_run.py` (Schritt), `catalog-load`, Compose-Dienst, Schritt in `harvest-cycle.ps1`,
  Abschnitt „Anzeige“ und `anzeige.md` in den Laufdateien, Befunde. Ein leeres `extent_basis` gilt wie in Migration 032
  als `source`.
