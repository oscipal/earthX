# A1 — Stufe „Anzeige“ und Anzeige-Block

- **Aufgabe:** A1 aus `docs/adr/0039-alles-anzeigbare-auf-die-karte.md` §10.2; Auftrag von Otto vom 29.11.2026.
- **Autonomiestufe:** B. Plan mit Fragen, danach Bau nach den Empfehlungen; Otto antwortet im PR.
- **Antworten (Otto, 29.11.2026, #469):** F1–F7 = 1; die Nachträge B11 (K5) und B13 bestätigt (§8).
- **Grundlage:** `adr/0039` (angenommen 28.11.2026, F1–F13 = 1, mit Schalter `paid_offer` für K4), `adr/0023` §7.2,
  `adr/0031` §8, `adr/0033` §4 und §8.5, `docs/plans/m5/v6-warteschlange.md` §8 und §9 (Wege als geordnete Regeln),
  `adr/0040`, `KLAERUNGEN.md` B11 (Nachtrag 27.11.) und B13, Entscheidungslog bis 29.11.2026. M5 ist abgenommen (#467).
- **Sichtbar wird nichts.** A1 legt Stufe, Daten und Regeln an. Den Block füllt erst A2 (Prüfschritt), auf die Karte
  kommt er mit A3 (Kartendienste).

---

## 1. Befund im Code [P]

| Stelle | Heute | Folge für A1 |
|---|---|---|
| `catalog/registry.py`, `LicenseTier` | `catalog`, `display`, `processing` | `display` gibt es, kein Eintrag nutzt es |
| `catalog/licences.py`, `_check_term` | Stufe über `catalog` nur für K1/K2; `CLASSES_ABOVE_CATALOG` | bleibt: Das ist die Stufe des **vollen** Wegs |
| `backend/catalog/licenses/terms.yaml`, Kopf | „A listed entry is always in tier catalog“ | Satz ändert sich (`adr/0039` §7.2, §11) |
| `discovery/report.py`, `_licence_block` | Lizenzblock jedes gelisteten Inhalts mit `tier: catalog` | bleibt (§3, F1) |
| `earthx_listed_entry` (Migration 021, 037) | eine Zeile je gelistetem Eintrag, `license_ref` als `a+b` | kein Anzeige-Block, keine Klasse in Postgres |
| `catalog/listed_search.py` | Lesepfad je Seite und je Eintrag; Fragmente `_ALSO_AT`, `LISTED_HEALTH` | ein Fragment mehr für den Block |
| `catalog/load.py` | ein Schritt je Aufgabe in einer Transaktion | ein Schritt mehr: Stufe der Blöcke nach Klasse und Schalter |
| `discovery/queue.py` | `WAYS = (FullWay(), ListedWay())`, Kommentar „display way goes between“ | `DisplayWay` dazwischen (V6 §8) |
| `discovery/steering.py` | `way: display` wird mit Verweis auf A2 abgelehnt | bleibt bis A2 (F4) |
| Migrationen | nur vorwärts (`catalog/schema.py`), Prüfsumme je Datei gepinnt | Rückweg ist neu (F3) |

## 2. Lizenzstufe „Anzeige“, getrennt von `processing`

Regel je Klasse (F7–F9 = 1, Otto 28.11.2026; `adr/0039` §7.2):

| Klasse | Stufe auf dem Weg „Anzeige“ | Export (A8) | Arten |
|---|---|---|---|
| K1, K2 | `display` | ja | alle |
| K3 | `display` | nein | alle |
| K4 | `display`, solange `paid_offer: false`; sonst keine (Grund `licence_switch`) | nein | alle |
| K5 | `display_unmodified` | nein | nur Kartenbilder (`map_wms`, `map_wmts`, `map_ogcapi`) |
| K6, K7, unbekannte Lizenz | keine (Grund `licence`) | — | — |

- **Ort:** neues Modul `earthx/catalog/display.py` mit `DisplayTier` (`display`, `display_unmodified`), `DisplayKind`
  (die fünf Arten aus `adr/0039` §3), `DisplayGrant` (Stufe, Export, Grund) und `display_grant(classes, rules)`. Mehrere
  Lizenzen eines Eintrags (`a+b`): die engste Stufe, Export nur, wo alle ihn erlauben (wie `licences._narrowest`).
- **Getrennt von `processing`:** Die Stufe in `terms.yaml` bleibt die Stufe des vollen Wegs. Die Anzeige-Stufe steht in
  keiner Datei, sie folgt aus Klasse und Schalter. `LicenseTier` bekommt keinen neuen Wert; die drei Tupel
  `_TIER_ORDER` und der volle Weg bleiben unberührt (F1).
- **Schalter:** `backend/catalog/display_rules.yaml` mit genau `paid_offer: false`. Strenger Leser wie bei
  `approval_rules.yaml` (genau die Schlüssel, Wahrheitswert). A2 ergänzt die Freigaberegeln aus `adr/0039` §8.4 in
  derselben Datei. `catalog-load` liest und prüft sie mit allen anderen Dateien.

## 3. Anzeige-Block in Postgres

**Tabelle `earthx_listed_display` (Migration `042_listed_display.sql`)**, eine Zeile je gelistetem Eintrag mit Block,
Fremdschlüssel auf `earthx_listed_entry` mit `ON DELETE CASCADE` (F2). Keine YAML-Datei je Eintrag.

| Spalte | Inhalt (`adr/0039` §3) | Prüfung in der Datenbank |
|---|---|---|
| `kind` | `map_wms`, `map_wmts`, `map_ogcapi`, `vector`, `raster` | Liste |
| `endpoint` | geprüfte Adresse; die Kachel wird nur daraus abgeleitet | `https://` |
| `layer`, `style`, `format`, `tile_matrix_set` | je nach Art | WMS/WMTS mit Layer, WMTS mit Set, Kartenbild nur PNG/JPEG/WebP |
| `legend` | Adresse der Legende der Quelle oder `style` (eigener Stil) | `https://` oder `style` |
| `attribution` | Vermerk aus Capabilities bzw. Lizenz | — |
| `version`, `artifact` | Fassung der Quelle; Präfix `display/…` im Objektspeicher | Kartenbild ohne `artifact` |
| `bounds`, `min_zoom`, `max_zoom`, `checked_at` | Ausdehnung, Zoomstufen, letzte Prüfung | Zoom 0–24, min ≤ max |
| `tier` | `display` bzw. `display_unmodified`, leer wenn die Lizenz keine Anzeige erlaubt | `display_unmodified` nur für Kartenbilder |
| `state`, `hidden_reason` | `display_review`, `display_visible`, `display_hidden` mit Grund `licence`, `licence_switch`, `check_failed`, `changed` | Grund genau bei `display_hidden`; sichtbar nur mit `tier` und `approved_on` |
| `approved_on` | Tag der Freigabe nach Regeln (A2) | — |

**Stufe beim `catalog-load`** (`adr/0039` §7.2: „Wirkung beim nächsten `catalog-load`, ohne Lauf und ohne Anfrage an
die Quellen“), neuer Schritt `display blocks` nach den Freigaben:

1. Blöcke von Grabsteinen und abgelösten Einträgen werden gelöscht (ein Grabstein behält nichts, `adr/0033` §9; der
   volle Eintrag löst den Block mit ab, V6 §9 Punkt 3).
2. Für jede `license_ref` der übrigen Blöcke rechnet Python die Stufe aus `terms.yaml` und `display_rules.yaml`.
3. Ein `UPDATE` setzt `tier`. Erlaubt die Lizenz die Art nicht mehr, wird ein sichtbarer oder wartender Block
   `display_hidden` mit `licence` bzw. `licence_switch`. Erlaubt sie sie wieder, kehrt ein Block, den nur die Lizenz
   verbarg, zurück: `display_visible` mit Freigabe, sonst `display_review`. Ein aus anderem Grund verborgener Block
   behält seinen Grund. Ohne Änderung wird keine Zeile geschrieben.

**Lesepfad der API:** Ein sichtbarer Block erscheint im Dokument des Eintrags als `earthx:display` mit `kind`, `tier`,
`attribution`, `legend` (ja/nein), `bounds`, `min_zoom`, `max_zoom` (F5). **Nie** `endpoint`, `layer` oder `artifact`:
Die Adresse bleibt beim Server (B8, `adr/0039` §3). Ohne sichtbaren Block fehlt das Feld; heute also immer.

**Migration rückwärts lauffähig (F3):**

- **Additiv:** nur eine neue Tabelle, keine geänderte Spalte und keine geänderte Prüfung. Ein Image ohne A1 läuft
  gegen die neue Datenbank unverändert.
- **Rückweg:** `migrations/down/042_listed_display.sql` löscht die Tabelle und die Buchungszeile 042, damit ein
  späteres `catalog-load` sie wieder anlegt. Der Läufer liest nur `migrations/*.sql`; `down/` bleibt außen vor. Ein
  Test fährt hin, zurück und wieder hin.

## 4. Weg „Anzeige“ in der Warteschlange

`queue.WAYS = (FullWay(), DisplayWay(), ListedWay())`, wie in V6 §8 vorgesehen: Daten vor Bild vor Liste.

- **`blockers()`:**
  - `display_licence` (Abbruchregel 1 aus `adr/0039` §8.5): keine Anzeige-Stufe für die Lizenzen des Kandidaten,
    Grund `licence` bzw. `licence_switch`;
  - `display_form`: keine Datei des Kandidaten in einer Form, die ein Anzeige-Profil erkennt und die die Stufe erlaubt
    (K5 nur Kartenbilder). Die Formen kommen mit den Profilen aus A2 (`Context.display_forms`, heute leer).
- **`stops()`:** keine; die Abbruchregeln 2–17 bringt A2.
- **`confirms_hosts = False`** (F10), **`overridable`** leer.
- **Reihenfolge:** Kosten der Form (Kartenbild vor Vektor vor Raster, §8.3), dann Kategorie im Wechsel, älteste
  Freigabe zuerst.
- **Folge heute:** Weil es noch keine Form gibt, bleibt jeder Kandidat, den der volle Weg nicht nimmt, gelistet; neu
  steht bei ihm der Grund `display_form` (und ggf. `display_licence`). Die Textausgabe nennt den Abschnitt „to go, in
  this order“ und je Kandidat den Weg.

## 5. Nicht in A1

- Prüfschritt, Profile je Form, Abbruchregeln 2–17, Freigabe nach Regeln und ihre Schlüssel in `display_rules.yaml`,
  Allowlist aus Blöcken, Erkennung eines Wechsels von Lizenz, Herausgeber oder Host: A2.
- Kachel- und Legendenroute, Prüfung des Schalters je Kachelanfrage, Frontend-Ebene: A3.
- **Für A2/A3 aus dem Review von A1:** Ein Block bleibt stehen, wenn sein Eintrag `link_hidden`, `in_review`,
  `duplicate` oder `blocked` wird; der Lesepfad zeigt ihn dann nicht, weil er nur `published` liest. Die Allowlist aus
  den Blöcken (A2) und die Kachelroute (A3) müssen deshalb den Zustand des Eintrags mitprüfen, sonst griffe eine Sperre
  aus `blocked.yaml` nicht für die Anzeige. `docs/onboarding-lauf.md` liest `summary.go` heute als „voll anbinden“;
  sobald A2 Formen bringt, stehen dort auch Kandidaten des Wegs `display` (mit `way` je Eintrag).
- Export für K1/K2 (das Feld `export` in `DisplayGrant` liegt bereit): A8.
- Nachträge in `adr/0031` §8, `adr/0032` §5.3, `adr/0033` §4, Prinzip 13 und `architekturplan.md` 6.2/3.1
  (`adr/0039` §14): nächste Doku-Runde, nicht A1.

## 6. Nachtrag B11 (Vorschlag, Wortlaut aus `adr/0039`)

Steht im PR als eigener Commit in `KLAERUNGEN.md` B11; Otto bestätigt ihn im PR:

> **Nachtrag 2026-11-29 (`adr/0039` F7–F9 = 1, Otto 28.11.2026; bestätigt im PR zu A1):** Die Stufe hängt künftig an
> der Klasse *und* am Weg. Gelistete Einträge auf dem Weg „Anzeige“ bekommen die Stufe `display`: K1 und K2 wie
> bisher; K3 Anzeige ja, kein Export; K4 Anzeige ja, solange es kein kostenpflichtiges Angebot gibt (Schalter
> `paid_offer` in `backend/catalog/display_rules.yaml`); K6 und K7 nie. Für K5 gilt die engere Stufe
> `display_unmodified`: nur das unveränderte Kartenbild der Quelle, keine Kopie, kein eigener Stil. Ein unverändert
> durchgereichtes Kartenbild ist keine Bearbeitung [A, kein Rechtsrat]; Umprojektion und eigener Stil wären es. Der
> Satz oben zu ND-Datensätzen gilt damit für alles außer diesem Kartenbild. Der volle Weg bleibt beim Nachtrag vom
> 27.11.2026 (`processing` nur K1/K2).

## 7. Tests

- `display.py`: Stufe je Klasse, beide Stellungen von `paid_offer`, Mischungen (`a+b`), unbekannte Lizenz, Arten
  je Stufe; Leser von `display_rules.yaml` mit fehlendem, fremdem und falsch getyptem Schlüssel, leerer Datei.
- Migration und Store (Integration, zurückgerollte Verbindung): Prüfungen der Tabelle (Kartenbild mit `artifact`,
  sichtbar ohne Stufe, K5 mit Vektor, `http`), Schalter K4 hin und zurück ohne neuen Import, verborgener Block mit
  anderem Grund bleibt verborgen, Grabstein und Ablösung löschen den Block, zweiter Lauf schreibt keine Zeile.
- Rückweg: hin, zurück, wieder hin; danach dieselbe Tabelle.
- Lesepfad: `earthx:display` nur für sichtbare Blöcke, nie mit Adresse; K4 bei `paid_offer: true` ohne Feld.
- Warteschlange: Weg zwischen voll und gelistet, Gründe `display_licence` und `display_form`, eine Form aus dem
  Kontext führt zu `display` ohne Host-Stopp, K5 nur mit Kartenbild, Reihenfolge nach Kosten.
- Laufen lassen: Tests der geänderten Module (`catalog`, `discovery`, Integration des gelisteten Lesepfads und von
  `catalog-load`), `test_module_boundaries.py`, `test_migrations_stay_unchanged.py`, ruff, lint-imports. Kein Frontend.

## 8. Fragen an Otto

**F1 — Wo steht die Anzeige-Stufe?**
1. Abgeleitet aus Klasse und Schalter durch eine Regel im Code, in keiner Datei; `terms.yaml` behält die Stufe des
   vollen Wegs, der Lizenzblock gelisteter Inhalte bleibt `catalog`; die Stufe steht je Block in Postgres und wird bei
   jedem `catalog-load` neu gerechnet **(Empfehlung)**
2. Im Lizenzblock jedes gelisteten Inhalts (`tier: display`); ändert den Hash aller rund 100 000 Inhalte
3. Je Lizenz ein neues Feld `display_tier` in `terms.yaml`, von dir gesetzt

**F2 — Form des Blocks?**
1. Eigene Tabelle `earthx_listed_display`, 1:1 zum Eintrag **(Empfehlung)**
2. Spalten in `earthx_listed_entry`
3. Eine JSON-Spalte in `earthx_listed_entry`

**F3 — „Rückwärts lauffähig“?**
1. Additiv (altes Image läuft auf neuer Datenbank) und ein Rückweg-Skript unter `migrations/down/`, getestet;
   gilt künftig für jede neue Migration **(Empfehlung)**
2. Nur additiv, kein Rückweg-Skript
3. Wie 1, aber nur für diese Migration

**F4 — `way: display` in `onboarding.yaml`?**
1. Bleibt bis A2 abgelehnt; ohne Formen könnte der Weg ohnehin keinen Kandidaten nehmen **(Empfehlung)**
2. Schon in A1 erlaubt

**F5 — Feld im Lesepfad der API?**
1. `earthx:display` nur für sichtbare Blöcke, ohne Adresse, schon in A1 **(Empfehlung)**
2. Erst mit A3

**F6 — Nachtrag B13 (`adr/0039` §10.2 nennt ihn für A1)?**
1. Ja, ein Satz: „Der Anzeige-Block gelisteter Einträge liegt nur in Postgres (`earthx_listed_display`), keine Datei je
   Eintrag; die Regeln (`display_rules.yaml`) liegen in Git“, bestätigt im PR **(Empfehlung)**
2. Nein, B13 bleibt

**F7 — Gesamtabnahme des Blocks (Projektplan §4: „legt der Plan der ersten Aufgabe fest“)?**
1. Abgenommen, wenn A1, A2, A3, A4 und A6 gemergt sind und ein Harvest-Lauf bei dir mit Prüfschritt durchlief:
   Zahlen je Weg im Lauf-Bericht, Stichprobe bestanden, mindestens ein Eintrag je gebautem Weg auf der Karte; A2a als
   Vorschlagsliste vorgelegt; `adr/0040` S1–S4 gemergt. A5, A7, A8, A11 zählen nicht dazu **(Empfehlung)**
2. Keine Gesamtabnahme, nur je Aufgabe
3. Erst mit allen Aufgaben A1–A8

**Antworten (Otto, 29.11.2026, #469):** F1–F7 jeweils Option 1. Die Nachträge B11 (K5, §6) und B13 (F6) stehen
bestätigt in `KLAERUNGEN.md`; F3 gilt als Regel für jede neue Migration (Migrations-README); die Gesamtabnahme des Blocks
folgt F7 Option 1.

## 9. Umsetzung

Ein Draft-PR, Commits in dieser Reihenfolge: Plan; Stufe und Schalter; Migration mit Rückweg; Stufe beim
`catalog-load` und Lesepfad; Weg in der Warteschlange; `terms.yaml`-Kopf, Migrations-README und B11-Vorschlag;
Entscheidungslog.
