# A2a — Lizenzregeln für Einträge mit Kartenweg ohne eingestufte Lizenz

- **Aufgabe:** A2a aus `docs/adr/0039-alles-anzeigbare-auf-die-karte.md` §10.2 und §14, Auftrag von Otto vom 29.11.2026.
- **Stufe:** B. Lizenzen werden nie automatisch eingestuft: Dieser Plan bereitet die Einstufung vor, Otto entscheidet (§5).
- **Stand:** `main` bei `ef2302e`, Läufe unter `docs/harvest/laeufe/` (25., 27. und 29.11.2026), Zählung aus `adr/0039` Anhang A (Ottos Lauf vom 28.11.2026).
- **Antworten Otto (29.11.2026):** F1–F7 jeweils Option 1; F8 = 1 und F9 = 1 (§9, §10). Ottos Lauf des Skripts aus §6 am selben Tag (Ergebnis in §8). Neu gefragt: F8 (Fälle `not_granted`); dazu F9 aus der Auswertung.
- **Geändert in diesem PR:** dieser Plan; `terms.yaml` (F4, F5), `grant-to-all.yaml` (F4), `not_a_licence.yaml` (F6); Nachtrag in `adr/0039` §10.1 (F2); Entscheidungslog; nach F9 = 1 die Regel für Kennungen von RDF-Knoten in `catalog/licences.py` mit Test. Sichtbarkeit und `grants/*.yaml` bleiben unverändert; die Zeilen in `grants/` schreibt `discovery grants` im nächsten Lauf.
- **Echte Quellen:** nicht abgerufen. Die Links zu Lizenztexten in §4 sind die bekannten Adressen der Lizenzgeber, nicht neu geprüft.

**Belegstufen** wie in `adr/0039`: [P] Code und Regeln im Repo, [M] gezählt aus Dateien im Repo, [A] Einschätzung.

## 0. Kurzfassung

1. **Die 8 289 „unbekannten“ Lizenzen sind ein Fehler der Zählung, nicht des Laders.** Ein Fund mit mehreren Lizenzangaben trägt alle Kennungen, verbunden mit `+`, z. B. `cc-by-4.0+cc0-1.0`. Das Skript aus Anhang A vergleicht die ganze Zeichenkette mit `terms.yaml` und zählt deshalb jede zusammengesetzte Lizenz als `unknown`. Sichtbar ist heute nur, was Otto als K1–K5 eingestuft und freigegeben hat (§1).
2. **Damit schrumpft A2a.** Von den rund 14 500 Einträgen mit Kartenweg brauchen die rund 7 000 sichtbaren keine neue Lizenzregel. Sie brauchen nur eine Regel, welche Klasse eine zusammengesetzte Lizenz für die Anzeige hat (F1).
3. **Die wartenden rund 6 400 warten meist auf etwas, das schon entschieden ist.** Den größten Teil stellt nach den Läufen `other-closed` (K6, eingestuft, nie freigegeben) [A, Gegenprobe mit §6]. Neue Lizenzangaben gibt es wenige; sie betreffen zusammen unter 100 Funde im Lauf vom 29.11.
4. **Vorschläge:** fünf neue Lizenzen (K2–K4), zwei weitere Schreibweisen bekannter Lizenzen, eine Liste von Angaben, die keine Lizenz sind. Alles andere bleibt gesperrt (Tabelle §4).
5. **Zahlen aus Ottos Datenbank:** ein PowerShell-Skript (§6) bestätigt die Ursache und ordnet die wartenden Angaben nach der Zahl der Einträge mit Kartenweg.

## 1. Ursache der 8 289

### 1.1 Befund [P]

- `discovery/report.py:311` schreibt `license_ref = "+".join(licence.refs)`. `LicenceCatalogue.match` (`catalog/licences.py:164`) gibt je Fund alle Kennungen seiner Angaben zurück. Das Ergebnis ist eine Kennung je Lizenz, sortiert und mit `+` verbunden. Die Regel `license_rule` (`<quelle>/<herausgeber>/<a>+<b>`) ist genauso gebaut.
- Der Lader rechnet damit: `withdraw` (`catalog/listing_store.py:256`) zerlegt `license_ref` an `+`. Dann prüft er mit `LicenceCatalogue.granted`, ob jede Kennung in `terms.yaml` steht und dem Herausgeber freigegeben ist. `catalog-load` ruft `withdraw` bei jedem Lauf auf (`catalog/load.py:118`). Ein sichtbarer Eintrag, dessen Lizenz fehlt oder nicht mehr freigegeben ist, geht sofort zurück nach `needs_rule`.
- Das Skript aus `adr/0039` Anhang A verbindet dagegen über die ganze Zeichenkette: `LEFT JOIN terms t ON t.license_ref = l.license_ref`. Für `cc-by-4.0+cc0-1.0` gibt es keine Zeile, also `unknown`.

### 1.2 Ausgeschlossene Ursachen

| Vermutung | Prüfung | Ergebnis |
|---|---|---|
| Ältere Freigaben vor M5-67 mit Kennungen, die es nicht mehr gibt | Alle Fassungen von `terms.yaml` in der Git-Historie [M] | Nie wurde eine Kennung entfernt oder umbenannt; alle 36 stehen heute drin, das Skript hat 36 gelesen (`lauf.txt`) |
| Abweichende Schreibweisen | `license_ref` stammt nie aus dem Text der Quelle, nur aus der Kennung in `terms.yaml` [P] | ausgeschlossen; Schreibweisen wirken nur über `matches` und `spellings.yaml` |
| Fehler im Lader | `withdraw` bei jedem `catalog-load`; die Freigaben (`grants/*.yaml`) nennen nur die 27 Kennungen K1–K5 aus `grant-to-all.yaml` [P, M] | kein Fehler; K6 und `de-official-work` sind nirgends freigegeben |

### 1.3 Größenordnung [M, A]

Die Stichproben der Freigabedateien (`backend/catalog/approvals/*.yaml`) zeigen die Regel jedes gezogenen Eintrags. 11 von 180 Zufallsstichproben (6 %) haben eine zusammengesetzte Lizenz, über alle 298 Stichproben 30. Die häufigsten Paare:

| Paar | Stichproben |
|---|---|
| `cc-by-4.0+cc0-1.0` | 6 |
| `cc-by+opendata-swiss-by` | 8 |
| `cc0-1.0+dl-de-by-2.0` | 4 |
| `cc-by-nd-4.0+cc0-1.0` | 4 |
| `cc-by-sa+opendata-swiss-by-ask` | 3 |
| `cc-by+cc-by-4.0` | 2 |

6 % von 88 061 sichtbaren Einträgen wären rund 5 000. Die Stichprobe ist klein und je Stapel gezogen; 8 289 passt in die Größenordnung [A]. Dass 6 978 der 8 289 einen Kartendienst haben, passt ebenfalls [A]: Geoportale geben dem Dienst oft eine andere Lizenzangabe als den Dateien, z. B. CC BY für den Dienst und CC0 für die Daten.

**Zufall zu prüfen:** Der Lauf vom 29.11. meldet für govdata „Ausdehnung: … publisher 6978“, dieselbe Zahl wie die Kartendienste mit `unknown`. Das ist sehr wahrscheinlich Zufall (am 27.11. waren es 6 975). `ursache.csv` aus §6 klärt es.

### 1.4 Folge

- **„Sichtbar nur mit eingestufter Lizenz“ ist heute erfüllt.** An der Sichtbarkeit ist nichts zu ändern.
- Offen ist eine Regel, die A1 braucht: Welche Klasse hat eine zusammengesetzte Lizenz für die Anzeige? Das Paar `cc-by-nd-4.0+cc0-1.0` zeigt, warum: K1 und K5 zusammen. Die Flags des Eintrags sind heute schon die engsten aller Teile (`_narrowest` in `licences.py`, Plan A10). Für die Anzeige schlage ich dasselbe vor (F1).

### 1.5 Behebung (Vorschlag)

- **B1, Zählung:** Die Sicht aus Anhang A zerlegt `license_ref` an `+` und gibt die Menge der Klassen aus, z. B. `K1+K5`. So macht es das Skript in §6. Mit Ottos Lauf kommen die berichtigten Zahlen als Nachtrag in `adr/0039` §10.1, im selben PR (F2).
- **B2, Klasse für die Anzeige:** Mit A1 bekommt ein Eintrag die Einschränkungen aller seiner Lizenzen: Share-Alike aus einem Teil heißt ohne Export (wie K3), NC heißt unter dem Schalter `paid_offer` (wie K4), ND heißt nur unverändertes Kartenbild (wie K5). Mehrere Einschränkungen gelten zusammen. Umsetzung und Test in A1, nicht in diesem PR (F1).
- Am Lader und an der Ableitung ist nichts zu ändern.

## 2. Wer ohne eingestufte Lizenz wartet

### 2.1 Zerlegung der rund 14 500 (aus `adr/0039` §10.1)

| Teil | Einträge mit Kartenweg | was es ist | was es braucht |
|---|---|---|---|
| sichtbar mit `unknown` | 6 978 Kartendienste, dazu Vektor, Dateien, ZIP | zusammengesetzte Lizenzen aus K1–K5 (§1) | nur F1; keine Lizenzregel |
| `needs_rule` ohne Lizenz | 6 383 Kartendienste, dazu weitere Wege | wartende Funde, Grund siehe 2.2 | je Gruppe §4 |

### 2.2 Gründe des Wartens im Lauf vom 29.11.2026 [M, alle Wege]

Aus `docs/harvest/laeufe/2026-11-29/README.md` und den Classify-Auszügen. Wie viele davon einen Kartenweg haben, zeigt erst `wartend-gruende.csv` (§6).

| Quelle | `not_granted` | `unknown_licence` | `no_licence` | `no_access` |
|---|---|---|---|---|
| govdata | 8 585 | 1 619 | 109 | 3 793 |
| fsdi-stac | 45 | — | 60 | — |
| earth-search | — | 9 | — | — |
| opendata-swiss | — | — | — | 101 |

- **`not_granted`:** Jede Angabe ist eingestuft, aber eine Lizenz ist dem Herausgeber nicht freigegeben. Nach den Freigabedateien betrifft das nur K6 und `de-official-work`. Fälle ohne Herausgeber (`–`) bekommen keine Zeile. Die Warteliste des Laufs nennt unter den 20 größten Paaren 18-mal `dcat-de-other-closed` (Moers, Zentrale Stelle GDI-RP, rund 15 Verbandsgemeinden aus Rheinland-Pfalz, Landkreis Cham) und zweimal „ohne Herausgeber“.
- **`unknown_licence`:** 5 591 verschiedene Angaben in govdata; die 30 häufigsten wartenden decken zusammen rund 140 Funde (`lizenzangaben.md`). Der Rest sind Einzelfälle, darunter viele Angaben, die wie Prüfsummen aussehen (32 Hex-Zeichen).
- **`no_access`** ist keine Lizenzfrage (keine `https`-Adresse oder nur HTML-Seiten) und gehört nicht zu A2a. Nach `adr/0039` §10.1 haben die Einträge mit Kartenweg alle eine `https`-Adresse; die `no_access`-Fälle fallen deshalb fast alle unter `rest` [A].
- **Vermutung [A]:** Die 6 383 wartenden Kartendienste sind überwiegend `other-closed`. Die Verbandsgemeinden der GDI-RP veröffentlichen ihre Bebauungspläne als WMS. §6 prüft es.

## 3. Grundlage der Vorschläge

- Klassen K1–K7 nach `plans/m5/m5-20-lizenzliste.md` §1 und `adr/0039` §7.2. Eine neue Lizenz kommt als Eintrag in `terms.yaml` mit `licence_class`, Flags, `tier: catalog` (K3–K5) bzw. `processing` (K1, K2), `approved_on` von Otto.
- Weitere Schreibweisen einer eingestuften Lizenz kommen als `matches` in `terms.yaml`. `spellings.yaml` schreibt nur die Pipeline (S1–S3).
- Angaben, die keine Lizenz sind, kommen nach `not_a_licence.yaml` (Arten `feed`, `page`, `access`, `disclaimer`, `note`). Ein Fund nur mit solchen Angaben wartet dann als `no_licence`, nicht mehr als „wartet auf Einstufung“. Sichtbar wird er dadurch nie.
- Angaben über 200 Zeichen sind in den Laufdateien abgeschnitten. Der Lader vergleicht wörtlich, deshalb kommt ihr voller Text erst aus `wartend.csv` (§6).

## 4. Vorschläge je Gruppe

Geordnet nach Funden im Lauf vom 29.11. über alle Wege. Die Ordnung nach Einträgen mit Kartenweg folgt nach Ottos Lauf aus §6 (F7). „Bleibt gesperrt“ heißt: kein Bild, der Eintrag wartet weiter oder bleibt, wie er ist.

| # | Gruppe (Angabe) | Funde 29.11. | heute | Vorschlag | Begründung | Quelle |
|---|---|---|---|---|---|---|
| 0 | Zusammengesetzte Lizenzen aus K1–K5 (sichtbar) | ~8 300 Einträge | sichtbar, Klasse für Anzeige offen | **engste Einschränkungen aller Teile** (F1) | wie die Flags des Eintrags (A10); keine Lizenz neu einzustufen | — |
| 1 | `http://dcat-ap.de/def/licenses/other-closed` | 8 976 | K6, nicht freigegeben | **bleibt gesperrt** | „andere geschlossene Lizenz“: weder Weitergabe noch Bearbeitung zugesagt (B11) | <https://www.dcat-ap.de/def/licenses/> |
| 2 | Funde ohne Herausgeber mit K1–K5, z. B. `dl-de-by-2.0` | 282 (dazu 349 mit `other-closed`, wie #1) | nicht freigegeben, keine Zeile möglich | **bleibt gesperrt** | Freigaben gelten je Herausgeber (`adr/0033` L2); K2 verlangt die Nennung des Bereitstellers, die fehlt | <https://www.govdata.de/dl-de/by-2-0> |
| 3 | `officialWork`, `official-work`, `urhg/__5.html` | 294 | K1 `de-official-work`, bewusst nicht freigegeben | **bleibt gesperrt** | § 5 UrhG gilt nur für Gesetze, Verordnungen, Erlasse, Entscheidungen; Angabe zu weit verwendet (`m5-20-lizenzliste.md` §4) | <https://www.gesetze-im-internet.de/urhg/__5.html> |
| 4 | `other-open`, `other-opensource`, `andere`, `other-commercial` | 107 + 86 + 24 + 11 | K6 | **bleibt gesperrt** | nennen keine Bedingungen | <https://www.dcat-ap.de/def/licenses/> |
| 5 | `http://disclaimer.admin.ch`, Nutzungsbedingungen admin.ch | 38 + einzelne | K6 | **bleibt gesperrt** | Haftungsausschluss bzw. Website-Bedingungen, keine Lizenz für Daten | <https://www.admin.ch/gov/en/start/terms-and-conditions.html> |
| 6 | `mdd-nrw-nutzungsbedingungen` | 27 | wartet | **bleibt gesperrt** | Otto: keine Lizenz (K7, Kopf von `terms.yaml`) | — |
| 7 | `http://dcat-ap.de/def/licenses/dl-by-nc-de/1.0` | 7 | wartet | **K4**, neu `dl-de-by-nc-1.0`, J/N/J/N/J, `catalog` | Datenlizenz Deutschland – Namensnennung – nicht kommerziell 1.0 | <https://www.govdata.de/dl-de/by-nc-1-0> |
| 8 | „Nutzung der Daten nur nach Rücksprache mit dem Dateneigentümer“ | 7 | wartet | **bleibt gesperrt** | Erlaubnis im Einzelfall, keine Lizenz; als K6 nicht eintragbar (kein Lizenztext mit Adresse) | — |
| 9 | Seiten statt Lizenz: Impressum Wuppertal, Gutachterausschuss Wuppertal, `gars.nrw/impressum-wup`, `bezreg-koeln.nrw.de/geobasis-nrw`, `adv-online.de/Startseite`, `opendata.stadt-muenster.de/nutzungsbedingungen`, `http://dcat-ap.de/def/licenses` | 7 + 3 + 2 + 2 + 2 + 2 + 2 | wartet | **keine Lizenz** (`not_a_licence`, `page`) | Adresse einer Seite, nennt keine Lizenz. Münster ist eine Seite mit Nutzungsbedingungen; ob sie eine Standardlizenz nennt, prüft nur ein Abruf (F3, Option 2) | — |
| 10 | Hinweise: „Die Daten werden fortlaufend aktualisiert …“, Rohdaten (RFID, Kistler, Weigh-in-Motion, LoRaWAN), Fraunhofer IAIS, Cyface, GeoPackage, GeoJSON, Datenalterung, Projekt mDRONES4rivers (drei Fassungen), Bruchstücke „-“, „Es“, „Keine“ | 5 + 4 + 2 + 2 + 1 + 3 + 3 + 2 + 2 + 2 + 11 + 3 + 2 + 2 | wartet | **keine Lizenz** (`not_a_licence`, `note` bzw. `disclaimer`) | beschreiben Daten oder schließen Haftung aus, erlauben nichts. mDRONES4rivers nur als Anfang (`match: prefix`), weil die Angabe danach Personen nennt | — |
| 11 | `https://w3id.org/mdp/schema/license%23NO_LICENSE`, „Quelle: Toll Collect GmbH“ (nur Namensnennung), „AGB siehe …“ | 3 + 2 + 2 | wartet | **keine Lizenz** (`note`) | sagt ausdrücklich „keine Lizenz“ bzw. regelt nur die Nennung | — |
| 12 | `http://dcat-ap.de/def/licenses/bsd` | 5 | wartet | **K2**, neu `bsd`, J/J/J/N/J, `processing` | jede BSD-Fassung erlaubt Weitergabe, Bearbeitung, kommerzielle Nutzung mit Erhalt des Copyright-Vermerks; welche Fassung, sagt die Angabe nicht | <https://opensource.org/license/bsd-3-clause> |
| 13 | `https://sentinel.esa.int/documents/247904/690755/Sentinel_Data_Legal_Notice` (earth-search, ESA) | 5 | wartet | **K2**, neu `copernicus-sentinel-data`, J/J/J/N/J, `processing` | frei und offen, auch kommerziell und verändert; Pflicht ist der Vermerk „Copernicus Sentinel data [Jahr]“ bzw. „modified“ | <https://sentinel.esa.int/documents/247904/690755/Sentinel_Data_Legal_Notice> |
| 14 | `http://dcat-ap.de/def/licenses/gpl/3.0` | 3 | wartet | **K3**, neu `gpl-3.0`, J/J/J/J/J, `catalog` | Copyleft: Weitergabe der Bearbeitung nur unter GPL | <https://www.gnu.org/licenses/gpl-3.0.html> |
| 15 | `http://dcat-ap.de/def/licenses/cc-by-nc-sa/4.0`, `https://creativecommons.org/licenses/by-nc-sa/4.0/deed.en` | 3 + 2 | wartet | **K4**, neu `cc-by-nc-sa-4.0`, J/N/J/J/J, `catalog` | nicht kommerziell; dazu Share-Alike, also nach B2 auch ohne Export | <https://creativecommons.org/licenses/by-nc-sa/4.0/> |
| 16 | „This data base is made available under the Open Database License …“ (Text von OpenStreetMap) | 3 | wartet | **K3**, weitere Schreibweise von `odbl-1.0` | Standardtext für ODbL mit DbCL für Inhalte | <https://opendatacommons.org/licenses/odbl/1-0/> |
| 17 | „Alle veröffentlichten Statistiken - jeweils mit Stand 31.12. …“ und „Alle vom Luftfahrt-Bundesamt (LBA) veröffentlichten Statistiken …“ | 3 + 1 | wartet | **K2**, weitere Schreibweisen von `lba-free-use` | derselbe Text wie die beiden Angaben in `matches`, nur leicht anders gefasst | <https://www.lba.de> |
| 18 | Verkehrswarndienst Baden-Württemberg (RVWD, „der Abnehmer erkennt die Auflagen …“) | 2 | wartet | **bleibt gesperrt** | Bezug nach Rahmenrichtlinie mit Auflagen, keine offene Lizenz | — |
| 19 | Nur für Forschung oder Wissenschaft (FloWKar und andere), Mapillary-Bedingungen | je 1 | wartet | **bleibt gesperrt** | Nutzung auf einen Zweck beschränkt, mehr als NC | — |
| 20 | Angaben wie Prüfsummen (32 Hex-Zeichen) und übrige Einzelfälle | je 1 | wartet | **bleibt wartend**, keine Regel | ohne Lizenzaussage; ein Muster in `not_a_licence.yaml` wäre neuer Code und lohnt die Zahl nicht [A] | — |
| — | `no_licence` (keine Angabe) | 109 + 60 | wartet | **bleibt gesperrt** (K7) | keine Lizenz | — |

**Wirkung [A]:** #7 und #12–#17 bringen zusammen rund 30 Funde aus diesem Lauf (alle Wege), #9–#11 nehmen rund 70 aus der Liste „wartet auf Einstufung“. Die große Wirkung hat #0 (F1). #1 bis #5 bleiben nach bestehender Einstufung gesperrt; dort steht der größte Teil der wartenden Kartendienste.

## 5. Fragen an Otto

**F1 — Klasse einer zusammengesetzten Lizenz für die Anzeige (§1.5 B2)**

1. Die Einschränkungen aller Teile gelten zusammen (SA: ohne Export; NC: unter `paid_offer`; ND: nur unverändertes Kartenbild); umgesetzt und getestet mit A1. **Empfehlung**, weil es der Regel für die Flags entspricht.
2. Zusammengesetzte Lizenzen bekommen kein Bild, bis jemand sie einzeln ansieht.
3. Als Wahlrecht lesen (Doppellizenz): Es gilt die weiteste Lizenz.

**F2 — Berichtigte Zählung**

1. Du lässt das Skript aus §6 laufen; ich trage die berichtigten Zahlen als Nachtrag in `adr/0039` §10.1 ein, im selben PR. **Empfehlung.**
2. Die Zahlen bleiben nur in diesem Plan; `adr/0039` bleibt unverändert.

**F3 — Gruppen #1–#5 (K6, amtliches Werk, ohne Herausgeber)**

1. Bleiben gesperrt, kein weiterer Schritt. **Empfehlung.**
2. Eigene Folgeaufgabe, Stufe C: `license-checker` liest bei den größten Herausgebern mit `other-closed` (Moers, GDI-RP) und der Seite aus #9 (Münster) die tatsächlichen Nutzungsbedingungen. Dafür müssten echte Quellen abgerufen werden.

**F4 — Neue Lizenzen #7, #12, #13, #14, #15**

1. Alle wie vorgeschlagen (Klasse, Flags, Stufe, Kennung). Nach deiner Regel vom 20.11.2026 („K1 bis K5 für alle Herausgeber“) kommen sie auch nach `grant-to-all.yaml`; sonst blieben sie eingestuft, aber nicht freigegeben. **Empfehlung.**
2. Nur einzelne; bitte die Nummern nennen, z. B. „F4: 7, 13, 15“.
3. Keine.

**F5 — Weitere Schreibweisen #16 (ODbL) und #17 (LBA)**

1. Als `matches` eintragen. **Empfehlung.**
2. Nicht eintragen.

**F6 — Angaben, die keine Lizenz sind (#9, #10, #11)**

1. Alle nach `not_a_licence.yaml`. **Empfehlung.**
2. Nur die Seiten (#9).
3. Keine.

**F7 — Reihenfolge nach Kartenweg**

1. Du lässt zuerst das Skript aus §6 laufen und schickst mir `ursache.csv`, `zusammengesetzt.csv`, `wege-korrigiert.csv`, `wartend-gruende.csv` und die ersten rund 300 Zeilen von `wartend.csv`. Ich ordne §4 danach neu und prüfe, ob unter den Einzelfällen Gruppen mit vielen Kartendiensten stecken. Dann trage ich ein. **Empfehlung.**
2. Ich trage nach F4–F6 sofort ein; die Zahlen kommen später.

Antwort am Handy z. B.: „F1 1, F2 1, F3 1, F4 1, F5 1, F6 1, F7 1“.

## 6. Zahlen aus Ottos Datenbank

**Was es zählt:**

- `ursache.csv`: je Zustand, ob `license_ref` fehlt, einfach oder zusammengesetzt ist und ob ein Teil in `terms.yaml` fehlt. Erwartet für `visible`: kein Teil unbekannt.
- `zusammengesetzt.csv`: je Zustand jede zusammengesetzte (oder unbekannte) `license_ref` mit ihren Klassen und der Zahl der Einträge.
- `wege-korrigiert.csv`: `wege.csv` aus Anhang A mit zerlegten Klassen, z. B. `K1+K2`.
- `wartend-gruende.csv`: wartende Einträge mit Kartenweg (jeder Weg außer `rest`) je Grund, Quelle und ob ein Kartendienst dabei ist.
- `wartend.csv`: dieselben Einträge je Gruppe gleicher Lizenzangaben, mit Zahl der Einträge und der Herausgeber.

**Was es nicht schreibt:** keine Kennung, keinen Titel, keine Adresse, keine Fläche. Lizenzangaben sind auf 1 000 Zeichen gekürzt, Zeilenumbrüche stehen als `\n`, E-Mail-Adressen als `<email>`. Freitexte können trotzdem Namen enthalten (z. B. mDRONES4rivers). Bitte `wartend.csv` überfliegen, bevor du Zeilen schickst.

**Aufruf** (Windows PowerShell 5.1, im Wurzelverzeichnis des Repos auf `main`, `docker compose up -d postgres` läuft). Der Block unten wird aus diesem Plan auf dem PR-Branch gelesen und neben das Repo geschrieben; die Sicht der Wege liest das Skript aus `adr/0039` Anhang A im Checkout. Ins Repo kommt nichts:

```text
git fetch origin claude/bold-brown-so2vto
$plan = (git show FETCH_HEAD:docs/plans/anzeige/a2a-lizenzregeln.md) -join "`n"
$block = [regex]::Match($plan, '(?s)<!-- a2a-zaehlung-start -->\s*```powershell\n(.*?)\n```').Groups[1].Value
New-Item -ItemType Directory -Force ..\earthx-ausgaben | Out-Null
Set-Content -Encoding UTF8 ..\earthx-ausgaben\a2a-zaehlung.ps1 $block
powershell -NoProfile -ExecutionPolicy Bypass -File ..\earthx-ausgaben\a2a-zaehlung.ps1
```

Ausgabe nach `..\earthx-ausgaben\a2a\`. Das Skript enthält nur ASCII. Die SQL-Abfragen sind an einer Wegwerf-Datenbank mit synthetischen Zeilen geprüft (zusammengesetzte, unbekannte und fehlende Lizenz, alle Wartegründe, Angabe mit E-Mail und Schrägstrich am Ende). Das PowerShell drumherum folgt Anhang A und ist nicht gelaufen.

<!-- a2a-zaehlung-start -->
```powershell
<#
.SYNOPSIS
    A2a (adr/0039 section 10.2): why visible entries carry a licence that terms.yaml seems not to know, and which
    licence statements the waiting entries with a way to the map name. No ids.

.DESCRIPTION
    Windows PowerShell 5.1, no extra modules. Run it from the repository root on main while the compose service
    `postgres` runs. Reads backend\catalog\licenses\terms.yaml for the licence classes and the view of
    docs\adr\0039-alles-anzeigbare-auf-die-karte.md (Anhang A) for the ways, both from the checkout, and asks Postgres
    through `docker compose exec`. Writes to ..\earthx-ausgaben\a2a\ next to the repository, never into it. No id,
    title, address or area is written; licence statements are cut at 1000 characters, line breaks written as \n, e-mail addresses masked.
#>
$ErrorActionPreference = 'Stop'
$repo = (Get-Location).Path
if (-not (Test-Path (Join-Path $repo 'docker-compose.yml'))) { throw 'Bitte aus dem Wurzelverzeichnis des Repos starten' }
$termsFile = Join-Path $repo 'backend\catalog\licenses\terms.yaml'
$adrFile = Join-Path $repo 'docs\adr\0039-alles-anzeigbare-auf-die-karte.md'
foreach ($file in @($termsFile, $adrFile)) { if (-not (Test-Path $file)) { throw "Nicht gefunden: $file" } }
$out = Join-Path (Split-Path -Parent $repo) 'earthx-ausgaben\a2a'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$OutputEncoding = New-Object System.Text.UTF8Encoding $false

$pattern = '(?m)^- license_ref:\s*([a-z0-9][a-z0-9.-]{0,63})\s*\r?\n\s+licence_class:\s*(K[1-7])\s*$'
$pairs = [regex]::Matches((Get-Content -Raw -Encoding UTF8 $termsFile), $pattern)
if ($pairs.Count -eq 0) { throw "Keine Lizenzklassen in $termsFile gefunden" }
$values = ($pairs | ForEach-Object { "('{0}', '{1}')" -f $_.Groups[1].Value, $_.Groups[2].Value }) -join ', '

$found = [regex]::Match((Get-Content -Raw -Encoding UTF8 $adrFile), '(?s)\$view = @''\r?\n(.*?)\r?\n''@')
if (-not $found.Success) { throw "Die Sicht aus Anhang A fehlt in $adrFile" }

$own = @'
CREATE TEMP VIEW a2a_terms AS SELECT * FROM (VALUES __TERMS__) t(license_ref, licence_class);
CREATE TEMP VIEW a2a_entry AS
SELECT l.dataset_id, l.source_id, l.source_key, l.publisher, l.waiting_reason, l.license_ref,
       CASE l.state WHEN 'published' THEN 'visible' ELSE l.state END AS state_group,
       CASE WHEN l.license_ref IS NULL THEN 'none' WHEN l.license_ref LIKE '%+%' THEN 'composite' ELSE 'single' END
         AS ref_kind,
       (SELECT count(*) FROM unnest(string_to_array(l.license_ref, '+')) p
         WHERE p NOT IN (SELECT license_ref FROM a2a_terms)) AS parts_unknown,
       (SELECT string_agg(DISTINCT coalesce(t.licence_class, '?'), '+' ORDER BY coalesce(t.licence_class, '?'))
          FROM unnest(string_to_array(l.license_ref, '+')) p LEFT JOIN a2a_terms t ON t.license_ref = p) AS classes
FROM public.earthx_listed_entry l
WHERE l.state IN ('published', 'link_hidden', 'in_review', 'needs_rule');
CREATE TEMP VIEW a2a_waiting AS
WITH ways AS (
  SELECT dataset_id, string_agg(DISTINCT way, '+' ORDER BY way) AS ways
  FROM adr39_kind WHERE way <> 'rest' GROUP BY dataset_id
)
SELECT e.waiting_reason, e.source_id, e.publisher, w.ways,
       coalesce((SELECT string_agg(DISTINCT c, ' || ' ORDER BY c) FROM (
         SELECT left(replace(replace(regexp_replace(regexp_replace(regexp_replace(x, '^\s+|\s+$', '', 'g'), '/$', ''),
                    '[^\s@<>"()]+@[^\s@<>"()]+', '<email>', 'g'), E'\r', '\r'), E'\n', '\n'), 1000) AS c
         FROM jsonb_array_elements_text(coalesce(r.extracted -> 'licence_statements', '[]'::jsonb)) x) y
         WHERE c <> ''), '(none)') AS statements
FROM a2a_entry e
JOIN ways w ON w.dataset_id = e.dataset_id
LEFT JOIN public.earthx_record_state r ON r.source_id = e.source_id AND r.source_key = e.source_key
WHERE e.state_group = 'needs_rule';
'@
$view = $found.Groups[1].Value.Replace('__TERMS__', $values) + "`n" + $own.Replace('__TERMS__', $values)

$queries = [ordered]@{
    'ursache'         = "SELECT state_group, ref_kind, parts_unknown > 0 AS has_unknown_part, count(*) AS entries FROM a2a_entry GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
    'zusammengesetzt' = "SELECT state_group, license_ref, classes, count(*) AS entries FROM a2a_entry WHERE ref_kind = 'composite' OR parts_unknown > 0 GROUP BY 1, 2, 3 ORDER BY 4 DESC, 2"
    'wege-korrigiert' = "SELECT k.state_group, coalesce(e.classes, 'none') AS classes, k.way, count(DISTINCT k.dataset_id) AS entries FROM adr39_kind k JOIN a2a_entry e ON e.dataset_id = k.dataset_id GROUP BY 1, 2, 3 ORDER BY 1, 3, 2"
    'wartend-gruende' = "SELECT waiting_reason, source_id, ways LIKE '%map_service%' AS map_service, count(*) AS entries FROM a2a_waiting GROUP BY 1, 2, 3 ORDER BY 4 DESC"
    'wartend'         = "SELECT waiting_reason, source_id, ways LIKE '%map_service%' AS map_service, statements, count(*) AS entries, count(DISTINCT publisher) AS publishers FROM a2a_waiting GROUP BY 1, 2, 3, 4 ORDER BY 5 DESC, 4"
}

foreach ($name in $queries.Keys) {
    $sql = $view + "`nCOPY (" + $queries[$name] + ") TO STDOUT WITH (FORMAT csv, HEADER, DELIMITER ';');`n"
    $lines = $sql | docker compose exec -T postgres sh -c 'psql -X -q -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB'
    if ($LASTEXITCODE -ne 0) { throw "psql scheiterte bei $name (Exit $LASTEXITCODE)" }
    $lines | Set-Content -Encoding UTF8 (Join-Path $out "$name.csv")
    Write-Host ('{0,-16} {1} Zeilen' -f $name, [math]::Max(0, @($lines).Count - 1))
}
@("A2a Zaehlung, $(Get-Date -Format s)", "Lizenzen aus terms.yaml: $($pairs.Count)") |
    Set-Content -Encoding UTF8 (Join-Path $out 'lauf.txt')
Write-Host "Fertig: $out"
```

## 7. Nach Ottos Antworten (im selben PR)

- `terms.yaml`: neue Einträge nach F4 mit `approved_on` des Antworttags, weitere `matches` nach F5. Lange Angaben im vollen Wortlaut aus `wartend.csv`.
- `not_a_licence.yaml`: Zeilen nach F6.
- `grant-to-all.yaml`: die neuen Kennungen nach F4 = 1. Die Zeilen in `grants/*.yaml` schreibt danach `discovery grants` im nächsten Lauf; Otto merged sie wie jede Freigabe.
- `adr/0039` §10.1: Nachtrag mit den berichtigten Zahlen nach F2.
- Tests: `backend/tests/catalog` (Lader der Lizenzdateien), `test_module_boundaries.py`, `ruff`, `lint-imports`.
- Entscheidungslog: eine Zeile mit Ottos Antworten.
- F1 setzt A1 um, nicht dieser PR.

## 8. Ergebnis von Ottos Lauf (29.11.2026)

`lauf.txt`: 36 Lizenzen aus `terms.yaml`. Die Ausgabe hat PowerShell in Codepage 850 gelesen. Umlaute stehen deshalb verschoben in den Dateien (z. B. `├ñ` für `ä`); für die Auswertung habe ich sie zurückgerechnet.

- **Ursache bestätigt** (`ursache.csv`): 8 308 sichtbare Einträge mit zusammengesetzter Lizenz, bei keinem fehlt ein Teil in `terms.yaml`. Die 2 sichtbaren ohne `license_ref` sind die Handeinträge aus `backend/catalog/listed/`. Die häufigsten Paare (`zusammengesetzt.csv`): `cc0-1.0+dl-de-by-2.0` 3 205, `cc0-1.0+dl-de-zero-2.0` 2 032, `cc-by-4.0+dl-de-by-2.0` 826, `cc-by-nc-3.0-de+cc0-1.0+dl-de-zero-2.0` 803, `cc-by-nc-3.0-de+cc0-1.0` 492.
- **F1 ist schon umgesetzt:** A1 ([#469](https://github.com/oscipal/earthX/pull/469), auf `main`) bildet die Anzeige-Stufe eines Eintrags aus den Klassen aller seiner Lizenzen (`catalog/display.py`, `display_grant`): die engste Stufe, Export nur, wo alle Teile ihn erlauben. Dieser PR ändert daran nichts.
- **Berichtigte Zahlen je Weg:** Nachtrag in `adr/0039` §10.1. Kartendienste sichtbar und erlaubt: 16 985, davon 1 305 unter K4 durch eine zusammengesetzte Lizenz mit `cc-by-nc-3.0-de`.
- **Die 6 381 wartenden Kartendienste** (`wartend-gruende.csv`, govdata): `not_granted` 6 002, `unknown_licence` 373, `no_licence` 6. Bei fsdi-stac haben die wartenden Einträge keinen Kartenweg.
- **Gruppen aus §4 mit Kartenweg (F7):** Von den neuen Angaben stehen nur wenige an Einträgen mit Kartenweg (Zahl mit Kartenweg / davon Kartendienst): #7 `dl-by-nc-de/1.0` 6 / 6, #8 „Rücksprache“ 7 / 7, #9 `http://dcat-ap.de/def/licenses` 2 / 2, #14 `gpl/3.0` 1 / 1, #15 CC BY-NC-SA 4 / 0, #16 ODbL 3 / 0, sonst je 1–3 ohne Kartendienst. An der Reihenfolge der Vorschläge ändert das nichts.
- **Eingetragen nach F4–F6:** die fünf Lizenzen aus §4 (#7, #12–#15) in `terms.yaml` und `grant-to-all.yaml`, die ODbL-Angabe (#16) als `matches` von `odbl-1.0`. Dazu 21 Angaben in `not_a_licence.yaml`: 20 wörtlich, mDRONES4rivers nur mit dem Anfang (`match: prefix`), weil die Angabe danach Personen nennt.
- **Nicht eingetragen**, weil der volle Wortlaut fehlt (in den Laufdateien gekürzt, ohne Kartenweg also nicht in `wartend.csv`): die beiden LBA-Fassungen (#17) und „AGB siehe …“ (Zeilenumbruch nicht sicher). Sie warten weiter; der nächste Lauf zeigt sie wieder.

## 9. F8 — Fälle `not_granted` nach Lizenz und Herausgeber

**Befund [M, `wartend.csv`, zurückgerechnet mit dem Lader]:** Alle Kennungen K1–K5 sind schon jedem Herausgeber jeder Quelle freigegeben (`grant-to-all.yaml`, Otto 20.11.2026). **K1/K2-Lizenzen zusätzlich in `grant-to-all.yaml` aufzunehmen, gäbe deshalb keinen einzigen Eintrag frei.** `not_granted` entsteht, weil im selben Fund eine Lizenz steht, die nie freigegeben wird, oder weil ein Herausgeber fehlt.

| Gruppe | Einträge mit Kartenweg | davon Kartendienst | Herausgeber (Obergrenze) | was blockiert | würde frei durch |
|---|---|---|---|---|---|
| K1–K5 **und** K6 im selben Fund | 5 695 | **5 489** | 111 (Kartendienste) | `other-closed` bzw. `nb-gdikom-b` neben einer offenen Lizenz | nur eine neue Regel (F8) |
| davon `cc0-1.0` + `other-closed` | 5 064 | 5 062 | 71 | | |
| davon `cc0-1.0` + `other-closed` + `dl-de-by-2.0` | 147 | 147 | 13 | | |
| davon `cc-by-nc-3.0-de` + `cc0-1.0` + `other-closed` + `dl-de-zero-2.0` | 96 | 96 | 1 | | |
| davon `cc0-1.0` + `other-closed` + `dl-de-zero-2.0` | 62 | 62 | 7 | | |
| davon `other-closed` + `dl-de-by-2.0` | 47 | 40 | 5 | | |
| davon `cc-by-4.0` + `other-closed` | 161 | 27 | 2 | | |
| davon `cc-by-4.0` + `nb-gdikom-b` | 23 | 23 | 1 | | |
| nur K6 (`other-closed` 833, `other-open` 56, `other-opensource` 43, `nb-gdikom-b` 11, `andere` 2) | 945 | 431 | 102 | K6 | nichts (F3 = 1) |
| nur K1–K5, ohne Herausgeber | 112 | 81 | 0 | keine Zeile in `grants/` möglich | nichts (§4 #2) |
| amtliches Werk | 6 | 1 | 6 | `de-official-work` nicht freigegeben | nichts (F3 = 1) |

- Die Namen der Herausgeber stehen nicht in den Ausgaben des Skripts (nur ihre Zahl). Die Warteliste des Laufs vom 29.11. (`govdata-classify.md`) nennt für `other-closed` als größte: Moers 385, Zentrale Stelle GDI-RP 382, VG Daun 344, VG Gerolstein 310, VG Rhein-Mosel 295, VG Wittlich-Land 265, Landesbetrieb Küstenschutz Schleswig-Holstein 257, VG Bitburger Land 241, Rhein-Erft-Rur 241 (alle Wege, `mixed` und `nur K6` zusammen).
- **Warum der gemischte Fall eine echte Frage ist [P, A]:** govdata liefert eine Lizenz für den Datensatz (`license_id`) und je Ressource (`license`). `discovery/ckan.py` legt alle in eine Liste und merkt sich nicht, welche zu welcher Ressource gehört. Steht `other-closed` an der WMS-Ressource selbst, darf ihr Bild nicht angezeigt werden, auch wenn die Datei daneben CC0 ist. Steht `other-closed` an einer anderen Ressource, darf es. Heute ist das nicht zu unterscheiden.

**Entschieden (Otto, 29.11.2026): F8 = 1.** Die gemischten Fälle bleiben gesperrt, die 81 Kartendienste ohne Herausgeber auch. **Offener Punkt** (auch in `adr/0039` §14), Stufe B, plant Otto: `ckan.py` merkt sich die Lizenz je Ressource; für das Kartenbild entscheidet die Lizenz des Dienstes. Betroffen sind 5 489 Kartendienste (5 695 Einträge mit Kartenweg), davon 5 062 mit `cc0-1.0` und `other-closed`, 147 mit dazu `dl-de-by-2.0`, 96 mit `cc-by-nc-3.0-de`, `cc0-1.0`, `other-closed` und `dl-de-zero-2.0`, 62 mit `cc0-1.0`, `other-closed` und `dl-de-zero-2.0`, 40 mit `other-closed` und `dl-de-by-2.0`, 27 mit `cc-by-4.0` und `other-closed`, 23 mit `cc-by-4.0` und `nb-gdikom-b`. Der erste Lauf nach der Aufgabe zählt, wie viele frei werden.

Die Frage, wie gestellt:

**F8 — Funde mit offener Lizenz und K6 zugleich (5 489 Kartendienste)**

1. Bleiben gesperrt, bis die Lizenz je Ressource bekannt ist. Folgeaufgabe, Stufe B: `ckan.py` merkt sich die Lizenz je Ressource (`distributions[].license`). Für das Kartenbild entscheidet die Lizenz der Ressource des Dienstes, für den Eintrag bleibt es bei der engsten. Der erste Lauf danach zählt, wie viele der 5 489 frei werden. **Empfehlung:** Das ist die einzige Regel, die nicht raten muss.
2. Die offene Lizenz gilt, `other-closed` daneben wird übergangen. Gibt sofort bis zu 5 489 Kartendienste frei; falsch, wo `other-closed` am Dienst selbst steht.
3. Bleiben gesperrt, kein weiterer Schritt.

## 10. F9 — Kennungen von RDF-Knoten als Lizenzangabe

**Befund [M]:** 343 wartende Kartendienste (dazu 456 Einträge mit anderem Kartenweg) scheitern an Angaben wie `N2096d64d871f4ec3803085a35341272c`: `N` und 32 Hex-Zeichen, die Kennung eines leeren RDF-Knotens, die govdata statt einer Lizenz liefert. Bei 334 dieser Kartendienste ist alles andere K1/K2 (meist `dl-by-de/2.0`). Diese Kennungen sind je Eintrag verschieden, deshalb hilft keine Zeile in `not_a_licence.yaml`.

**Entschieden (Otto, 29.11.2026): F9 = 1, in diesem PR.** `LicenceCatalogue.is_not_a_licence` erkennt die Kennung eines RDF-Knotens (`BLANK_NODE`: genau `N` und 32 Hex-Kleinbuchstaben, als ganze Angabe). Sie zählt wie eine Zeile in `not_a_licence.yaml`: Über die Lizenz entscheiden dann die übrigen Angaben; steht nur sie da, wartet der Fund als `no_licence`. Der Test in `backend/tests/catalog/test_licences.py` prüft die Grenzen (kleines `n`, Großbuchstaben, 31 und 33 Stellen, ohne `N`, kein Hex, eingebettet in einen Text). Die Regel ändert den Code-Fingerabdruck der Ableitung; der nächste Lauf leitet deshalb alle Funde neu ab. Wirkung bei den 343 Kartendiensten: 334 mit K1/K2 gehen durch die Freigabe nach Regeln, 4 bleiben wegen K6 gesperrt, 5 warten als `no_licence`. Bei den 456 Einträgen mit anderem Kartenweg: 431 mit K1–K3, 19 mit K6, 6 mit weiterer unbekannter Angabe.

Die Frage, wie gestellt:

**F9 — Wie mit solchen Kennungen umgehen?**

1. Neue Regel im Lader: Eine Angabe aus genau `N` und 32 Kleinbuchstaben-Hex ist nie eine Lizenz (wie `not_a_licence.yaml`, aber als Muster). Code in `catalog/licences.py` mit Test, eigener kleiner PR, Stufe B. Danach werden rund 334 Kartendienste mit K1/K2 nach den Regeln freigegeben. **Empfehlung.**
2. Dasselbe, aber schon beim Extrahieren in `discovery/ckan.py` verwerfen.
3. Nichts tun; die Einträge warten weiter.

