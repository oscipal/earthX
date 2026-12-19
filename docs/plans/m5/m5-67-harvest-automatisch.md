# M5-67 — Harvest ohne Handarbeit

**Status (24.11.2026):** Plan angenommen (Otto, 24.11.2026): F1, F4–F11 je 1; F2 und F3 ersetzt durch Ottos Zusatz „jeder Eintrag erst nach bestandener Prüfung seines eigenen Links“ (§4, §4a–§4d, §18a); F12 = 2 und „ungeprüft heißt unsichtbar“ (Otto, 24.11.2026, §18b); F13 = 1, F14 = 1, A18 angenommen (§18c). **Teil 1 fertig** (24.11.2026); Teil 2 umgesetzt (§21); **Fix 1** nach Ottos erstem Probelauf, **Fix 2** nach dem zweiten (§22), **Fix 4** nach dem zweiten Lauf vom 25.11. (§22b). **Stufe B.** Teil 1 (Plan, Nachträge, Backend-Bausteine) in [#408](https://github.com/oscipal/earthX/pull/408), Teil 2 (Skript, Freigabe nach Regeln, Laufdateien) danach.
**Aufgabe:** M5-67, Auftrag von Otto vom 24.11.2026.
**Entscheidung Otto (24.11.2026):** Die Lauf-Freigabe geht von Otto auf feste Regeln über (`adr/0033` F1, Option 2, nachgelagerte Stichprobe). Otto übernimmt Haftung und Verantwortung. Lizenzen werden nie automatisch neu eingestuft. Grundsatz: **Im Zweifel wartet ein Fund; nie wird eine unsichere Lizenzangabe veröffentlicht.** Ziel: Otto startet einen Lauf mit einem Doppelklick, sonst nichts. Was er bisher aus dem Terminal kopiert hat, steht danach im Repo.
**Grundlagen:** `adr/0033` (§5–§11 mit den Nachträgen vom 23.11. und 24.11.), `plans/m5/m5-20-freigabe-geernteter-eintraege.md` (§10, §12, §13a–§13h, §14, §16), `adr/0002` (keine Abrufe realer Quellen aus der Sitzung, Tests ohne Netz), `adr/0025` §6.5 (P1), `scripts/harvest-report.ps1`, Entscheidungslog bis 24.11.2026, `projektuebersicht.md` Prinzipien 12, 15, KLAERUNGEN B8, B11.
**Betroffen:** `scripts/` (neu `harvest-cycle.ps1`), `backend/earthx/discovery/` (neue Schritte), `backend/earthx/catalog/approvals.py` und `licences.py`, `backend/catalog/` (neue Daten-Dateien), `docker-compose.yml` (Dienste im Profil `harvest`), `docs/harvest/` (neu), README. **Nicht:** `.github/`, `.claude/`, `CLAUDE.md`, `.importlinter`, `terms.yaml`, `geodata.yaml` (außer §12 nach F9), `blocked.yaml`.

Belegstufen wie in `adr/0025`: **P** am Quelltext gelesen (Stand `main` 7b8e8e8), **S** Vorwissen, **A** eigene Ableitung. Aus dieser Sitzung geht keine Anfrage an eine Quelle und keine an Ottos Datenbank.

---

## 1. Ziel und Grenzen

**Ziel:** Ein Doppelklick auf „EarthX Harvest“ erntet alle freigegebenen Quellen, bildet Bericht und Stapel, prüft die Stichprobe selbst, gibt nach festen Regeln frei, legt alle Ausgaben als Dateien in **einen** PR, wartet auf grüne Pflicht-Checks, merged und startet die Plattform neu. Am Ende steht im Fenster eine kurze Meldung. Was offen bleibt, steht in `docs/harvest/befunde.md`; eine spätere Session arbeitet es mit dem Satz „Arbeite die offenen Harvest-Befunde ab“ ab.

**Grenzen (fest):**

- Lizenzen stuft nur Otto ein (`terms.yaml`). Die Pipeline ordnet höchstens eine **neue Schreibweise** einer schon eingestuften Standardlizenz zu, nach den Kriterien in §7.
- Die Freigaben je Herausgeber schreibt weiter `harvest-grants` aus `grant-to-all.yaml` (Ottos Entscheidung vom 20.11.2026, `adr/0033` §6.2). Das ist Anwendung einer Entscheidung, keine Einstufung.
- Kein Abruf realer Quellen aus einer Session (`adr/0002`). Das Skript läuft nur bei Otto. Tests nutzen eine Transport-Attrappe am `Gateway` und eine `docker`-/`gh`-Attrappe.
- Kein self-hosted runner, keine Änderung an `.github/`, kein Zeitplan: Otto startet selbst.
- Ausgehende Requests nur über `gateway` (B8), auch die Linkprüfung.
- Lokale Ausgaben nur nach `..\earthx-ausgaben\`, nie ins Repo-Verzeichnis außerhalb des Commits.
- **Nicht Teil:** ein Klassifikator, der aus Ottos Entscheidungen lernt (§17, nur Ausblick); Kandidaten des vollen Wegs und `discovery propose` (M5-20 PR 2); eine Freigabe-Oberfläche (`adr/0033` A3).

## 2. Ausgangslage [P]

Heute (M5-20 §16) tippt Otto je Lauf rund 15 Befehle: `git switch main`, `git pull`, `docker compose build`, `docker compose up -d`, je Quelle `harvest`, `harvest-grants` auf einem eigenen Branch mit Commit, Push und PR, je Quelle `harvest-report.ps1 -Classify` und ohne `-Classify`, je Quelle `git push` und ein Draft-PR, Häkchen in der Freigabedatei, `decision`, Merge, wieder `pull`, `build`, `up -d`. Die Ausgaben von `-Classify` hat er aus dem Terminal kopiert; die Sitzungen sahen sie nur, wenn er sie an einen PR hängte.

Was schon da ist und bleibt:

| Teil | Stelle | Was er tut |
|---|---|---|
| Harvest | `discovery/harvest.py`, Dienst `harvest` | ein Lauf je Quelle; veraltete Extraktor-Version wird ohne Anfrage neu ausgewertet (`_reextract(outdated_only=True)`); `robots.txt` beachtet |
| Bericht | `discovery/report.py`, Dienst `harvest-report` | Stapel, Fingerabdruck, Stichprobe (15 zufällig, 15 gezielt), Freigabedatei `decision: pending`, `--classify` |
| Freigaben je Herausgeber | `discovery/grants.py`, Dienst `harvest-grants` | `grants/<quelle>.yaml` aus der Datenbank und `grant-to-all.yaml` |
| Veröffentlichen | `catalog/approvals.py`, `catalog-load` | `approved` und Fingerabdruck gleich → `published`; `excluded_rules`; `revoked_on`; ohne abgehakte Stichprobe Ladefehler (Prinzip 12) |
| Rücknahme | `blocked.yaml`, `revoked_on`, A23 | unverändert |
| Gateway für Quellen | `discovery/source_gateway.py` | Takt je Host aus `hosts.yaml` über Postgres, `robots.txt` |

## 3. Ablauf eines Laufs

```mermaid
flowchart TD
  A[Doppelklick EarthX Harvest] --> B[Prüfen: git, gh, sauberer Checkout, main, pull]
  B --> C[Docker prüfen, sonst starten; compose up -d --build]
  C --> D[Branch harvest/Tag]
  D --> E[je Quelle: harvest]
  E --> F[Schreibweisen §7, harvest-grants]
  F --> G[je Quelle nach dedupe_rank: report mit Warnzeichen §5 und Classify-Auszug]
  G --> H[je Stapel: Linkprüfung §4]
  H --> I[je Stapel: Freigabe nach Regeln §6]
  I --> J[Laufdateien und befunde.md §9]
  J --> K[Commits, Push, gh pr create]
  K --> L{Pflicht-Checks grün?}
  L -->|ja| M[Merge-Commit, pull, compose up -d --build]
  L -->|nein oder Zeitlimit| N[kein Merge, Branch bleibt, Meldung]
  M --> O[Meldung FERTIG]
```

Schritte des Skripts `scripts/harvest-cycle.ps1` (Windows PowerShell 5.1, nur ASCII im Quelltext wie `harvest-report.ps1`):

1. **Start:** Ordner `..\earthx-ausgaben\<Tag>-<Uhrzeit>\` anlegen, `Start-Transcript` dorthin; Sperrdatei gegen einen zweiten Start; Standby für die Dauer des Laufs verhindern (A4).
2. **Prüfen:** `git`, `gh` und `docker` vorhanden; `gh auth status` angemeldet; Checkout sauber (`git status --porcelain`), sonst Abbruch (F1); auf `main` wechseln, `git pull --ff-only`.
3. **Docker:** `docker info`; antwortet es nicht, Docker Desktop starten und bis zu 5 min warten. Dann `docker compose up -d --build` und warten, bis `catalog-load` fertig ist.
4. **Branch** `harvest/<Tag>-<HHmm>`, immer mit Uhrzeit (Otto, 25.11.2026, §22a). Vorher schließt der Lauf die Draft-PRs früherer gescheiterter Läufe und löscht ihre Branches (§22, A10 neu).
5. **Ernten:** Images des Profils `harvest` leise bauen (`--progress quiet`, wie M5-20 §13e), dann je Quelle mit `enabled: true` ein Lauf `harvest <quelle>`. Scheitert eine Quelle (Host antwortet nicht, `robots`), ist das ein Befund dieser Quelle, kein Abbruch; ihr Bericht entfällt in diesem Lauf (A2), und das Fenster sagt es: „Ernte <Quelle> gescheitert: …“ und später „Bericht <Quelle> uebersprungen: …“ (§22b.3). Eine planmäßige Pause (Exit-Code 75, §22) ist dagegen ein Erfolg: der Bericht der Quelle läuft weiter, die Pause steht als Hinweis im Bericht des Laufs.
6. **Lizenzen:** `harvest-spellings` schreibt neue Schreibweisen nach §7 in `backend/catalog/licenses/spellings.yaml`; `harvest-grants` für alle Quellen (neue Herausgeber bekommen `grant-to-all.yaml`). Danach die Images neu bauen, damit der Bericht beides kennt.
7. **Bericht** je Quelle in der Reihenfolge `dedupe_rank`, dann ID (FSDI zuerst, M5-20 §16): Stapel, Warnzeichen (§5), Stichprobe aus den Funden **ohne** Warnzeichen, Freigabedatei `pending`, Bericht `.md`, Classify-Auszug (A14).
8. **Linkprüfung** (§4): neue und erneut vorgelegte Einträge aller Stapel, dann der Bestand nach Rotation (§4a), im Budget; Verbergen und Zurückholen nach §4a mit Schutz nach §4c; Ergebnis der Stichprobe in die Freigabedatei.
   - **Nachtrag 2026-11-25 (M5-20 PR 2):** danach **Kandidaten des vollen Wegs** (`harvest-propose`, M5-20 §14.1.6) für die geernteten Quellen; eigener Commit `backend/catalog/candidates`; scheitert der Schritt, läuft der Lauf weiter (Befund `KANDIDATEN`).
9. **Freigabe nach Regeln** je Datei (§6): `decision`, `decided_on`, `decided_by: rules`, `ok` je Eintrag, `excluded_entries`.
10. **Laufdateien** (§9): `docs/harvest/laeufe/<Tag>/`, `docs/harvest/befunde.md` fortschreiben, PR-Text.
11. **Git:** kleine Commits (Freigaben je Herausgeber; Schreibweisen; Bericht und Freigabe je Quelle; Laufdateien und Befunde), `git push -u origin harvest/<Tag>-<HHmm>`, `gh pr create` (kein Draft, Titel „Harvest run <Tag>“).
12. **Warten** auf die vier Pflicht-Checks „Backend — lint and tests“, „Frontend — lint, types and tests“, „Module boundaries (import-linter)“, „Compose topology“ (`gh pr checks --json name,bucket`, alle `pass`), höchstens 90 min (A11).
13. **Merge** mit Merge-Commit (`gh pr merge --merge --delete-branch`), `git switch main`, `git pull --ff-only`, `docker compose up -d --build`; `catalog-load` veröffentlicht die freigegebenen Stapel.
14. **Ende:** eine Zeile `FERTIG: …` (Quellen, veröffentlicht, wartend, offene Befunde) oder `FEHLER in Schritt …` (§10); `Read-Host` hält das Fenster offen.

Ein Lauf ohne neuen Stapel und ohne neue Befunde erzeugt keinen PR (`adr/0025` K5); die Meldung sagt das.

## 4. Linkprüfung jedes Eintrags (Punkt 2; Zusatz Otto 24.11.2026)

**Vorgabe Otto (24.11.2026, ersetzt F2 und F3):** Ein gelisteter Eintrag wird erst sichtbar, wenn **sein eigener Link** die automatische Prüfung bestanden hat, nicht nur die Stichprobe. Wer nicht besteht, bleibt unsichtbar und kommt nach Muster gruppiert in die Befundliste. Gilt für geerntete Einträge; Handeinträge unter `listed/` schreibt `catalog-load` wie bisher.

**Bestanden** heißt, alle drei Punkte gelten:

| Punkt | Bestanden, wenn | Grund bei Fehlschlag |
|---|---|---|
| Antwort | `GET` auf den Link „Source“ endet nach höchstens 5 Weiterleitungen mit `200` und HTML | `http_<code>` (z. B. `http_404`) |
| Keine Start-, Fehler- oder Login-Seite | die Seite nach den Weiterleitungen ist nicht die Startseite des Hosts (Pfad leer, `/`, nur ein Sprachteil oder `index.*`, wo der Link tiefer zeigte); `<title>` nennt keinen Fehler („404“, „nicht gefunden“, „not found“, „Fehler“, „error“ …) und die Seite ist keine Anmeldung (Pfad mit `login`, `signin`, `anmelden`, `auth`, oder ein Passwortfeld, wo Titel und Kennung fehlen); Beispiel: GENESIS Statistik Sachsen „Tabelle zu groß für nicht registrierte Nutzer“ mit Rücksprung zur Startseite | `start_page`, `error_page`, `login_page` |
| Titel oder Kennung | der Titel des Datensatzes (normalisiert wie die Suche: Kleinschreibung, ohne Akzente, jede Folge anderer Zeichen ein Leerzeichen) steht im sichtbaren Text, in `<title>`, einer `<meta>`-Angabe (`og:title`, `twitter:title`, `description` …), im JSON-LD oder im `canonical`-Link; bei Titeln mit mindestens 4 Wörtern ab 4 Zeichen genügen 80 % dieser Wörter. **Oder** eine Kennung des Datensatzes (Schlüssel bei der Quelle, z. B. CKAN-Name oder UUID, Collection-ID, DCAT-Kennung; mindestens 6 Zeichen) steht an einer dieser Stellen | `no_title` |

- **Nicht prüfbar** (`unchecked`): `robots.txt` verbietet den Pfad, keine Verbindung, Timeout, `429`, `5xx` (je einmal wiederholt), Antwort größer als 2 MiB. **Ungeprüft heißt unsichtbar** (Otto, 24.11.2026): ein neuer Eintrag bleibt unsichtbar, ein schon sichtbarer wird verborgen, bis eine Prüfung besteht. Eine Adresse, die das Gateway ablehnt (privates Netz, kein `https`), fällt durch.
- **Weiterleitung auf einen anderen Host** ist erlaubt (z. B. `doi.org` → Anbieter); der Zielhost steht im Ergebnis. Die Prüfung von Titel oder Kennung deckt Prinzip 15 ab (keine fremde Seite).
- **Zugang** spielt keine Rolle: Bestellung, Konto, kostenpflichtig und „auf Anfrage“ werden weiter gelistet (Vorgabe 14.11.2026), sofern der Link sicher auf die Seite des Datensatzes führt. Eine Seite mit Bestell- oder Anmeldeknopf besteht, wenn Titel oder Kennung dort stehen; eine Weiterleitung auf eine Anmeldeseite besteht nicht.
- **Muster** des Links für die Gruppierung: Host und Pfad, in dem Kennungen des Datensatzes durch `{id}` und Teile mit Ziffern oder mehr als 40 Zeichen durch `{x}` ersetzt sind; Abfrage nur mit den Namen der Parameter (z. B. `www.govdata.de/suche/daten/{id}`, `www.geoportal.rlp.de/map?LAYER[id]&LAYER[zoom]`). Ein Fragment (`#…`) gehört dazu, weil der Server es nie sieht (§4d).
- **Über `gateway`:** Allowlist = die Hosts der Links dieses Laufs; Takt aus `hosts.yaml`, sonst 1 Verbindung und 1 s Abstand je Host (M5-20 A6); `Crawl-delay` aus `robots.txt` gilt, wenn größer; der Zeiger je Host liegt in Postgres (M5-37), gilt also auch zusammen mit dem Harvest. Das Gateway gibt dafür die Adresse nach den Weiterleitungen zurück (neues Feld `url` der Antwort, sonst unverändert).
- **Ergebnis** je Eintrag in Postgres (Tabelle `earthx_link_check`, Migration 037: Adresse, Host, Muster, Ergebnis, Grund, Status, Zielhost, Zeit, Schutz nach §4c). Ein Ergebnis gilt nur für die Adresse, mit der es geprüft wurde: ändert die Quelle den Link, ist der Eintrag ungeprüft. In der Freigabedatei steht es nur für die Stichprobe (`check`), in den Laufdateien als Zahlen je Host und Muster mit Beispielen.
- **Lizenzhinweis auf der Seite** nur zur Information in der Stichprobe (Name oder Adresse der Lizenz im Text: ja/nein).

### 4a. Sichtbar, verborgen, zurück

- **Neuer oder erneut vorgelegter Eintrag** (`in_review`): `publish` macht ihn nur sichtbar, wenn seine Freigabedatei `approved` ist **und** seine letzte Prüfung mit der aktuellen Adresse `passed` ist und nicht unter dem Schutz nach §4c steht. Sonst bleibt er `in_review` und kommt mit dem nächsten Lauf wieder in den Stapel; ist er dann geprüft, wird er sichtbar. Das gilt auch für eine Freigabe von Hand.
- **Veröffentlichter Eintrag mit Fehlschlag:** neuer Zustand `link_hidden`, unsichtbar wie jeder Zustand außer `published`, **nicht gelöscht**: Inhalt, Freigabedatei und Datum bleiben. Besteht er eine spätere Prüfung mit derselben Adresse und unverändertem Inhalt, wird er wieder `published`, ohne neue Freigabe (er war schon freigegeben). Ändert die Quelle Inhalt oder Link, geht er wie ein veröffentlichter Eintrag nach U1 (`adr/0033` §11) in die Prüfung.
- **Bestand beim ersten Lauf:** Alle veröffentlichten geernteten Einträge (rund 10⁵) werden geprüft, die neuen zuerst, dann der Bestand. **Am Ende jedes echten Laufs wird jeder veröffentlichte Eintrag ohne bestandene Prüfung seines aktuellen Links verborgen**, auch einer, den das Budget noch nicht erreicht hat (Otto, 24.11.2026: ungeprüft bleibt nicht sichtbar). Nach dem ersten echten Lauf ist also nur sichtbar, was in ihm bestanden hat; der Rest kommt mit den folgenden Läufen zurück. Empfehlung: den ersten echten Lauf mit größerem Budget starten (`--minutes`), der Probelauf zeigt vorher, wie viel das Budget schafft.
- **Rotation (vgl. M5-24):** Jeder sichtbare und jeder verborgene Eintrag wird erneut geprüft, wenn seine letzte Prüfung älter als 30 Tage ist, die ältesten zuerst. Weil Otto die Läufe selbst startet, gilt „etwa einmal im Monat“ nur bei mindestens einem Lauf im Monat.
- **Budget je Lauf:** höchstens 180 min Prüfzeit (in `linkcheck.yaml`); was nicht drankommt, folgt im nächsten Lauf. Reihenfolge: neue und erneut vorgelegte Einträge, dann nie geprüfte des Bestands, dann die ältesten Prüfungen.

### 4b. Laufzeit des ersten Laufs [A]

Die Hosts werden parallel geprüft, jeder in seinem Takt; die Laufzeit bestimmt der Host mit den meisten Links: **Dauer ≈ max über die Hosts von (Links × Abstand)**. Die Verteilung auf Hosts kennt nur Ottos Datenbank; geschätzt aus den Stichproben der Freigabedateien (je 30 Einträge, `backend/catalog/approvals/`):

| Quelle | Einträge | Host laut Stichprobe | geschätzte Links | Abstand | Dauer |
|---|---|---|---|---|---|
| govdata | 94 258 | `www.govdata.de` (17 von 30) | ≈ 53 000 | `robots.txt` sperrt Crawler außer großen Suchmaschinen (Kommentar in `sources/govdata.yaml` [P]) | keine Anfrage, alle nicht prüfbar (§4d) |
| govdata | | `www.gkd.bayern.de` (4 von 30) | ≈ 12 500 | 1 s | ≈ 3,5 h |
| govdata | | je rund 3 000–9 000: Schleswig-Holstein, Sachsen, Rheinland-Pfalz u. a. | | 1 s | ≈ 1–2,5 h, parallel |
| opendata-swiss | 7 790 | `opendata.swiss` (14 von 30) | ≈ 3 600 | `Crawl-delay` 10 s, falls wie bei `ckan.opendata.swiss` [S] | ≈ 10 h |
| fsdi-stac | 305 | `data.geo.admin.ch` (30 von 30) | 305 | 1 s | ≈ 5 min |

**Schätzung:** ohne GovData-Katalogseiten rund 4–10 h Prüfzeit für den Bestand, bei 180 min je Lauf also 2–4 Läufe; mit einer `robots`-Freigabe für `www.govdata.de` (§4d) kämen bei 1 s Abstand rund 15 h dazu. Die Stichproben sind klein (30 je Quelle), die Zahlen sind Größenordnungen. Der Probelauf (§18a) zählt vor der ersten Anfrage die Links je Host und rechnet Links × Abstand aus; diese Tabelle steht dann in den Laufdateien.

### 4c. Schutz je Host und Muster

Fällt in einem Lauf bei einem Host oder einem Muster ein großer Anteil durch, liegt es eher an der Prüfung als an den Daten (z. B. eine Seite, die ihren Inhalt per Skript lädt, oder ein falsch gebautes Muster).

- **Schwelle (Vorschlag, in `linkcheck.yaml`):** mindestens **20 gefragte** Links (bestanden, fehlgeschlagen oder ohne Antwort) und mindestens **25 % Fehlschläge oder ohne Antwort** in diesem Lauf, je Host und je Muster (A18). Ohne Antwort zählt, weil sonst ein Host, der gerade nicht antwortet, mit „ungeprüft heißt unsichtbar“ ganz verschwände; `robots.txt` und eine unbestätigte Adressform zählen nicht. [A] Echte tote Links liegen nach den Stichproben vom 21.–24.11. deutlich darunter (kein Linkfehler in 4 × 30); ein falsches Muster fällt nahezu ganz durch.
- **Wirkung:** Für die Einträge dieses Hosts bzw. Musters wird in diesem Lauf **nichts verborgen und nichts freigegeben**: Veröffentlichte bleiben sichtbar, neue bleiben unsichtbar, auch die bestandenen. Die Ergebnisse stehen mit `guarded` in der Tabelle.
- **Befund oben:** Der Fall steht als erster Befund aus den Läufen in `befunde.md`, mit Zahlen, Gründen und 5 Beispielen, und in den Laufdateien. Ebenso ein Host, bei dem mehr als die Hälfte nicht prüfbar ist (z. B. `robots.txt`).
- **Grenze [A]:** Der Schutz zählt je Lauf. Ein Host, von dem in einem Lauf weniger als 20 Links fällig sind (Rotation bei kleinen Hosts), wird nie geschützt; fällt er durch, wird er Stück für Stück verborgen. Bei einem Lauf je Woche sind von einem Host mit 300 Einträgen rund 70 fällig. Teil 2 zeigt die Fehlschläge je Muster über mehrere Läufe in der Befundliste, damit ein solcher Fall auffällt.

### 4d. Muster, die voraussichtlich durchfallen, und Vorschläge

Aus den Stichproben der Freigabedateien [P] und dem Code; geprüft wird nichts aus der Sitzung.

| Muster | Was dagegen spricht | Vorschlag |
|---|---|---|
| `www.govdata.de/suche/daten/{x}` (Katalogseite, Rang 3, aus `catalog_page` der Quell-Datei) | (1) Das Muster ist laut Quell-Datei ungeprüft [P: „[S, not checked from a session]“]. In den Daten stehen daneben `/web/guest/suchen/-/details/…` (ältere Form des Portals [S]). Die Seite, die Otto am 19.11. im Browser als Beleg geöffnet hat, hat die Form `https://www.govdata.de/daten/-/details/govdata-metadatenkatalog` [P, `robots_exception.evidence`]; dieselbe Form nennt eine Seite des Statistikportals [S]. (2) `robots.txt` von `www.govdata.de` sperrt Crawler; geprüft werden kann die Seite dann nicht. | (a) `catalog_page` auf `https://www.govdata.de/daten/-/details/{name}` umstellen, sobald Otto im Browser bestätigt, dass `…/suche/daten/3d-meshes-brandenburg`, `…/web/guest/suchen/-/details/3d-meshes-brandenburg` und `…/daten/-/details/3d-meshes-brandenburg` auf dieselbe Seite führen bzw. welche nicht; `catalog_page` geht in die Extraktor-Version ein [P, `extract.py`], der nächste Harvest wertet deshalb alle Funde ohne Anfrage neu aus. (b) **F12 = 2, umgesetzt (§18b):** Prüfung über die CKAN-API, erst nach Ottos Bestätigung der Adressform. |
| `data.geo.admin.ch/browser#/collections/{id}` (FSDI, alle 305) | Der Teil nach `#` geht nie an den Server; jede Adresse liefert dieselbe Seite des STAC-Browsers ohne Titel. Fällt ganz durch, der Schutz (§4c) greift | **F13 = 1, umgesetzt (§18c):** Prüfung über die Collection `<endpoint>/collections/<id>`, die der Browser anzeigt (derselbe Host) |
| `www.geoportal.rlp.de/map?LAYER[…]` (Viewer mit Ebene) | Viewer laden Ebenen per Skript; Titel wohl nicht im HTML [A] | Befund nach dem Probelauf; Vorschlag dann mit den Zahlen |
| `opendata.swiss/de/dataset/{id}` | Ob das Portal den Titel im HTML liefert, ist aus der Sitzung nicht prüfbar; `<title>` und `og:title` genügen nach Ottos Regel | Probelauf zeigt es |
| GENESIS-Datenbanken (z. B. Statistik Sachsen) | Tabellen über einer Größe nur angemeldet, Rücksprung zur Startseite | fällt als `start_page` durch, wie gewollt |

## 5. Warnzeichen am Fund

Rein aus den Metadaten, ohne Anfrage, im Bericht über **alle** Funde des Stapels. Ein Fund mit Warnzeichen kommt nicht in die Stichprobe, wird nicht veröffentlicht (`excluded_entries`, §6) und steht in der Befundliste. Die Wörter liegen als Daten in `backend/catalog/flags.yaml` (wie `geodata.yaml`), nicht im Code.

| Code | Warnzeichen | Beispiel (24.11.) |
|---|---|---|
| W1 | Titel enthält einen Begriff ohne Geodaten (`not_geo_terms`, `software_terms` aus `geodata.yaml`) oder ein Wort auf `*statistik`, `*statistiken`, obwohl die Regel R-G den Fund hält | „Bibliothekenstatistik …“, „Aktuelle Lage … zum Corona-Virus“ |
| W2 | Herausgeber steht in `not_geo_publishers` oder `statistics_publishers`, der Fund wird trotzdem gehalten | Identitas AG „Katzen – Verteilung pro Gemeinde“ |
| W3 | Link „Source“ ist eine allgemeine Anbieterseite: letzter Pfadteil `home`, `index`, `start`, `startseite` (mit oder ohne Endung) oder höchstens ein Pfadteil (Sprachteil zählt nicht, wie §13h) | — |
| W4 | Kategorie unplausibel: `optical`, `radar` oder `elevation`, aber weder Raster noch Dienst unter den Distributionen | Gemeindefinanzen „Auszahlungen …“ unter „Optical imagery“ |
| W5 | Titel nennt eine Kopie oder einen Test: `kopie`, `copy`, `test`, `testdaten`, `dummy`, `draft`, `entwurf` als ganzes Wort | „[BfTMAP] KOPIE MItarbeiter als Dienst“ |
| W6 | Mail-Adresse oder Telefonnummer in Titel oder Beschreibung (keine Person im Eintrag, `adr/0033` §5) | — |
| W7 | Titel kürzer als 4 Zeichen oder ein Dateiname (endet auf `.csv`, `.zip`, `.shp`, `.xlsx`, `.pdf` …) | — |

- **Fehlalarm aufheben:** Liste `cleared` in `flags.yaml` mit `dataset_id`, Code und Datum; Otto (oder eine Session auf seinen Auftrag, per PR) trägt ein, der nächste Lauf nimmt den Fund wieder auf.
- Ein Fund mit Warnzeichen bleibt `in_review` und kommt mit jedem Lauf wieder in den Stapel, solange das Warnzeichen besteht; die Befundliste führt ihn einmal, nicht je Lauf.

## 6. Freigabe nach Regeln (Punkt 3)

**Ein Stapel wird `approved`, wenn alles gilt:**

1. **Lizenzen:** Jeder Eintrag des Stapels hat eine Regel aus `terms.yaml` (bzw. einer Schreibweise nach §7) und `grants/`; das gilt schon heute, sonst wartet er (`needs_rule`). Einstufungen kommen nur aus `terms.yaml` auf `main`, die der Lauf nie ändert.
2. **Linkprüfung:** entfällt als Bedingung für den Stapel (F2 ersetzt): Jeder Eintrag wird nur mit eigener bestandener Prüfung sichtbar (§4a). Die Stichprobe zeigt das Ergebnis für die nachgelagerte Durchsicht.
3. **Warnzeichen:** Funde mit Warnzeichen sind vorher herausgenommen (§5); ein Stapel, in dem nach dem Herausnehmen nichts bleibt, wird nicht freigegeben.
4. **Größe:** höchstens 5 000 Einträge und höchstens 25 % der schon veröffentlichten Einträge der Quelle, mindestens aber 200 (F6). Ein Sprung darüber deutet auf einen Fehler der Pipeline (z. B. eine kaputte Regel R-G) und wartet auf Otto.
5. **Lauf ohne Fehler:** der Bericht hat keinen Fund als „fehlerhaft“ gezählt (M5-20 A22), oder höchstens 1 %.

**Wirkung:**

- **Erfüllt:** `decision: approved`, `decided_on: <Tag>`, `decided_by: rules`; je Eintrag der Stichprobe `ok: true` bei bestandener Prüfung, sonst `ok: false`; `excluded_entries` = Funde mit Warnzeichen. `catalog-load` veröffentlicht nach dem Merge die übrigen Einträge mit bestandener Prüfung (§4a).
- **Nicht erfüllt:** `decision: pending`, `decided_by: null`; die Datei wird trotzdem gemergt (nichts wird sichtbar, `adr/0033` §8.4), der Grund steht in der Befundliste. Otto kann sie später von Hand freigeben (wie bisher: Häkchen, `decision`, Merge), oder der nächste Lauf übernimmt die Funde in seinen Stapel (`adr/0033` §8.3, Takt).
- **Nie automatisch:** `rejected`, `excluded_rules`, `revoked_on`. Das bleiben Ottos Werkzeuge.

**Änderungen an der Freigabedatei** (`catalog/approvals.py`): neue Felder `decided_by` (`rules`, `otto`, `null`), `excluded_entries` (Liste von IDs), je Eintrag der Stichprobe `check`. Prüfung beim Laden: `decided_by: rules` nur mit `check` an jedem Eintrag der Stichprobe; `excluded_entries` nur IDs des Stapels (gegen die Datenbank in `publish`). Alte Dateien ohne die Felder bleiben gültig (`decided_by` fehlt = von Hand). `publish` überspringt `excluded_entries`; sie bleiben `in_review`.


## 7. Neue Schreibweisen einer eingestuften Lizenz

**Standardlizenz:** ein Eintrag in `terms.yaml` der Klassen K1–K5 mit einer SPDX-Kennung aus der SPDX-Liste (z. B. `CC-BY-4.0`, `CC0-1.0`, `DL-DE-BY-2.0`, `DL-DE-ZERO-2.0`, `ODbL-1.0`) oder mit einer festen Adresse des Lizenzgebers (die Nutzungsbedingungen von opendata.swiss). Nicht: amtliches Werk (`de-official-work`), K6, K7, eigene Lizenzen eines Herausgebers (`lba-free-use`).

**Eindeutig zuordenbar** ist eine Angabe, die bei wartenden Funden (`unknown_licence`) steht, nur nach einer dieser Regeln und nur, wenn sie zu **genau einer** Standardlizenz führt:

| Regel | Angabe | Gleich, wenn |
|---|---|---|
| S1 Adresse | eine URL | nach Normalisierung gleich einer Adresse in `matches` dieser Lizenz: `http`/`https`, `www.`, Groß-/Kleinschreibung des Hosts, `/` am Ende, Anhänge `/legalcode`, `/deed.<sprache>`, `.html`, `/index.html`, Sprachteil der Adresse |
| S2 Kennung | ein kurzer Text ohne Leerzeichen-Sätze | gleich der SPDX-Kennung oder einer Kurzform aus dem Vokabular `dcat-ap.de/def/licenses/` (z. B. `dl-by-de/2.0`), ohne Unterschied von Groß-/Kleinschreibung, `-`, `_`, Leerzeichen und `.`; **mit** Versionsnummer |
| S3 Schreibung | ein Freitext | gleich einer Angabe in `matches` dieser Lizenz nach Angleichen von Leerraum, Anführungszeichen, Gedankenstrichen und Groß-/Kleinschreibung |

**Nie zugeordnet:** eine Angabe ohne Versionsnummer; eine Angabe, die zwei Lizenzen nennt oder zu zwei führt; ein Freitext mit Zusätzen (Haftungsausschluss, Quellenvermerk), der nicht nach S3 gleich ist; NC, ND oder SA, wo die Lizenz es nicht hat (und umgekehrt); Feeds, Seiten und Hinweistexte (§13b). Diese Angaben warten und stehen in `lizenzangaben.md` und der Befundliste, mit Zahl und den häufigsten Herausgebern, damit Otto sie einstuft oder als Schreibweise einträgt.

**Ablage:** eigene Datei `backend/catalog/licenses/spellings.yaml`, geschrieben nur von `harvest-spellings`: je Zeile `license_ref`, die Angabe wörtlich, Regel S1–S3, `added_on`. `licences.py` lädt sie zusätzlich zu `matches`; jede Angabe gehört weiter zu höchstens einer Lizenz (Ladefehler sonst). `terms.yaml` bleibt Ottos Datei. `withdrawn_on: <Tag>` an einer Zeile nimmt die Zuordnung zurück (A23: sofort unsichtbar); die Zeile bleibt stehen, damit kein späterer Lauf sie wieder einträgt. Einträge, die erst durch eine neue Schreibweise eine Regel bekommen, sind in der Stichprobe gezielt dabei (`why: new_spelling`, vor `new_rule`).

## 8. Rücknahme und nachgelagerte Stichprobe (Punkt 4)

- **Rücknahme wie bisher:** `blocked.yaml` (Eintrag, Herausgeber, Host, Quelle; Grabstein) und `revoked_on` in einer Freigabedatei (der ganze Lauf). Neu dazu `cleared` in `flags.yaml` (§5) und `withdrawn_on` an einer Zeile in `spellings.yaml` (§7). Alles sind Dateien, die Otto am Handy im Editor von GitHub ändern kann; der nächste Lauf holt sie mit `git pull` und `catalog-load` wendet sie an.
- **Im Bericht des Laufs** (`docs/harvest/laeufe/<Tag>/README.md` und PR-Text) ein Abschnitt **„Seit dem letzten Lauf automatisch veröffentlicht“**: je Quelle die Zahl der Einträge, die mit `decided_by: rules` sichtbar wurden, und eine Stichprobe von 10 zum Nachsehen (Titel, Link, Lizenzregel, Herausgeber; gezogen mit dem Fingerabdruck als Startwert). Darunter je Freigabedatei die Zeile, die den Lauf zurücknimmt (`revoked_on: <Tag>` in `<Datei>`).

## 9. Ausgaben im Repo (Punkt 4b)

**Je Lauf ein Ordner** `docs/harvest/laeufe/<Tag>/` (am selben Tag `<Tag>-2`, `<Tag>-3` …; ebenso die Freigabedateien, §22b.1), im PR des Laufs:

| Datei | Inhalt |
|---|---|
| `README.md` | Kopf (Tag, Quellen, Dauer, Ergebnis), Zahlen je Quelle (Anfragen, Funde, Ergebnis nach Zustand, Warten nach Grund), Entscheidung je Stapel mit Begründung nach §6, „Seit dem letzten Lauf automatisch veröffentlicht“ (§8), Verweise auf die übrigen Dateien und die Freigabedateien |
| `<quelle>-classify.md` | Auszug aus `--classify`: Ergebnis, Warten, Ausdehnung, Ortstexte ohne Treffer (30), Nicht-Geodaten je Herausgeber, Schnittstellen-Links, Dubletten mit Beispielen, Lizenzangaben (die 20 häufigsten wartenden) |
| `warnzeichen.md` | Funde mit Warnzeichen je Code und Quelle: Zahl, bis zu 10 Beispiele mit Titel, Link, Herausgeber, ausschlaggebendem Wort und den Signalen, die R-G und die Kategorie entschieden haben |
| `lizenzangaben.md` | neue Angaben: automatisch zugeordnet (Regel, Lizenz, Zahl) und wartend (Zahl, häufigste Herausgeber) |
| `fehler.log` | Fehler und Warnungen des Laufs, bereinigt; „keine“, wenn leer |

Die Stichprobe mit dem Ergebnis der Linkprüfung steht im Bericht `.md` neben der Freigabedatei (`backend/catalog/approvals/`), wie bisher.

**Bereinigung** vor dem Schreiben (eine Funktion, mit Tests): keine AOI (der Lauf kennt keine); keine Hashes (kein SHA-256, kein Inhalts-Hash; der Fingerabdruck steht nur in der Freigabedatei, wie bisher); in Adressen fallen Abfrageparameter mit Signatur- oder Schlüsselnamen weg (`signature`, `sig`, `token`, `key`, `apikey`, `access_token`, `expires`, `X-Amz-*`, `X-Goog-*`); keine Umgebungsvariablen, keine Pfade außerhalb des Repos, keine Personen (`adr/0033` §5). Was `docker` und `git` vollständig ausgeben, bleibt im Protokoll unter `..\earthx-ausgaben\`.

**`docs/harvest/befunde.md`** (die erste Fassung liegt in diesem PR):

- **Kopf:** wofür die Datei da ist und was eine Session mit „Arbeite die offenen Harvest-Befunde ab“ tut: diese Datei und den letzten Laufordner lesen; Regeldaten (`geodata.yaml`, `flags.yaml`, `place_names.yaml`, Code) per Draft-PR ändern; nie eine Lizenz einstufen; `blocked.yaml` und `revoked_on` nur vorschlagen.
- **Offen, von Hand:** Befunde von Otto oder Sessions mit Kennung `H-<Tag>-<nn>`, Datum, Quelle, Beschreibung, Beispielen, Stand.
- **Offen, aus den Läufen:** der Lauf schreibt diesen Abschnitt neu: je Befund eine Kennung aus Art, Quelle und Schlüssel (z. B. `W1 opendata-swiss <dataset_id>`, `LIZENZ govdata <Angabe gekürzt>`, `STAPEL govdata pending: Linkprüfung 3 Fehler`, `QUELLE data-gv-at nicht erreichbar`), erstes und letztes Datum, Zahl, bis zu 3 Beispiele, Verweis auf den Laufordner.
- **Erledigt:** abgehakt (`- [x]`) mit Datum; ein Lauf hakt einen Befund aus den Läufen ab, der nicht mehr auftritt. Befunde von Hand hakt die Session ab, die sie behebt.

## 10. Unbeaufsichtigt: Fehlerfälle (Punkt 4a)

| Schritt | Fall | Verhalten | Meldung im Fenster |
|---|---|---|---|
| 2 | `gh` fehlt oder nicht angemeldet | Abbruch, nichts geändert | „gh fehlt bzw. ist nicht angemeldet: siehe Einrichtung im Plan M5-67 §11.“ |
| 2 | Checkout nicht sauber | Abbruch (F1) | „Im Checkout sind ungesicherte Änderungen. Erst committen oder verwerfen.“ |
| 2 | `git pull` nicht vorspulbar | Abbruch | „main lässt sich nicht aktualisieren.“ |
| 3 | Docker startet nicht in 5 min | Abbruch | „Docker antwortet nicht. Docker Desktop öffnen und neu starten.“ |
| 5 | eine Quelle scheitert (Exit-Code 1 oder anderer als 0 und 75) | weiter mit den übrigen; Befund `QUELLE` mit der Fehlerzeile | in der Schlusszeile gezählt |
| 5 | eine Quelle pausiert planmäßig (Exit-Code 75: Seiten- oder Anfragegrenze, Ruhe auf Bitten der Quelle) | **kein Fehler**; Bericht der Quelle läuft; Hinweis im Bericht des Laufs, kein Befund | „Hinweis: <Quelle> hat planmäßig pausiert“ |
| 6, 7 | Bericht, Schreibweisen oder Freigaben scheitern | Laufdateien mit `fehler.log` committen, pushen, **Draft-PR**, kein Merge (F10) | „FEHLER im Bericht von <quelle>. Branch harvest/<Tag>, PR <Nummer>.“ |
| 8 | Linkprüfung scheitert als Ganzes | nichts verborgen, nichts Neues sichtbar; Stapel nach Regeln wie sonst; Befund | in der Schlusszeile gezählt |
| 11 | Push oder PR scheitert | Abbruch, Branch bleibt lokal | „Push gescheitert, Branch harvest/<Tag>-<HHmm> liegt lokal.“ |
| 12 | ein Pflicht-Check rot oder 90 min um | kein Merge, PR bleibt offen; Befund | „Checks nicht grün: <Name>. PR <Nummer> bleibt offen, nichts gemergt.“ |
| 13 | Merge abgelehnt (Branch-Schutz) | kein Merge | „Merge abgelehnt: <Grund von gh>. PR <Nummer> bleibt offen.“ |
| 13 | `compose up` nach dem Merge scheitert | gemergt, aber nicht veröffentlicht; Befund | „Gemergt, aber die Plattform startet nicht. Details: <Pfad>.“ |

Bei jedem Fehler: nichts gemergt, Branch bleibt stehen, Sperrdatei entfernt, Protokoll unter `..\earthx-ausgaben\<Lauf>\`. Ein offener PR eines früheren Laufs hält einen neuen Lauf nicht auf; er steht in der Befundliste (A10), außer er hat einen roten Pflicht-Check: den schließt der nächste Lauf selbst (§22b.5). Der neue Stapel übernimmt die Funde des alten (`adr/0033` §8.3).

## 11. Einmalige Einrichtung (Windows PowerShell 5.1, kein lokales Python)

Voraussetzung wie bisher: Git, Docker Desktop, der Checkout mit `.env`. Alles Python läuft in `docker compose`.

1. `gh` installieren (in PowerShell):

   ```powershell
   winget install --id GitHub.cli -e
   ```

   Danach ein neues PowerShell-Fenster öffnen.
2. Anmelden und `git` an `gh` binden (Browser, GitHub.com, HTTPS):

   ```powershell
   gh auth login
   gh auth setup-git
   ```

3. Im Checkout die Verknüpfung anlegen:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\harvest-cycle.ps1 -Install
   ```

   `-Install` prüft `git`, `gh` (Anmeldung), `docker` und `.env`, legt den Ordner `..\earthx-ausgaben\` und auf dem Desktop „EarthX Harvest“ an (Ziel: `powershell.exe -NoProfile -ExecutionPolicy Bypass -File <Checkout>\scripts\harvest-cycle.ps1`, Arbeitsordner der Checkout) und sagt, was fehlt.
4. Einmal prüfen, ob `gh` mergen darf: Ist für `main` eine Review-Pflicht eingestellt, lehnt GitHub den Merge des Skripts ab (§10). Dann Branch-Schutz anpassen oder den PR von Hand mergen.

Danach: Doppelklick. Der Lauf dauert je nach Quellen und CI rund 30–90 min [A]; der Rechner darf in der Zeit nicht ausgeschaltet werden.

## 12. Befunde aus der Freigabe am 24.11. (Punkt 5)

Alle sechs stehen als erste Einträge in `docs/harvest/befunde.md` (`H-2026-11-24-01` bis `-06`). Ursachen aus Code und Regeldaten abgeleitet [A]; die Sitzung hat weder die Datenbank noch die Funde.

| Nr. | Befund | Vermutete Ursache [A] | Vorschlag |
|---|---|---|---|
| 01 | „Betriebsstätte(n)“ zu breit; die Steuerstatistik von Destatis wurde gehalten | `*betriebsstätte(n)` und `*betriebsstaette(n)` sind Geo-Begriffe (§13h); ein Geo-Begriff hält auch Funde von Statistikämtern | **mit dieser Aufgabe:** die vier Begriffe aus `geo_terms` streichen; `prtr` bleibt, damit hält `PRTR_Betriebsstaetten_RLP` weiter (normalisiert „prtr betriebsstaetten rlp“, „prtr“ als ganzes Wort). Test mit beiden Titeln |
| 02 | Fehltreffer „Gewerbesteuer: Steuerpflichtige … Kreise … (ab 2010)“ (Statistik Sachsen), „Aktuelle Lage … Aachen zum Corona-Virus“ | Gewerbesteuer: wahrscheinlich ebenfalls „Betriebsstätten“ im Titel oder in den Schlagworten (das Statistikamt hebt schwache Signale schon auf); Corona: „corona“ ist Nicht-Geo-Begriff, also hält ein Geo-Signal, vermutlich die Ausdehnung (Stadt Aachen, schwach) | Gewerbesteuer prüft der erste Lauf nach 01 (Classify-Auszug); Corona fängt W1 vor der Veröffentlichung. Beide sind schon veröffentlicht: hält R-G sie danach nicht mehr, setzt der Bericht die Zeile auf `not_geodata` (`listing_store`, im Bau mit Test belegt); sonst Vorschlag `blocked.yaml` (Grund `not_geodata`) an Otto |
| 03 | „Bibliothekenstatistik“ (Thurgau) nicht als Nicht-Geodaten erkannt | Nicht-Geo-Begriff ist `bibliotheksstatistik` (mit „s“); „statisti*“ trifft nur Wortanfänge. **Beim Bau gefunden [P]:** Der Fund hat als Ausdehnung den Kanton Thurgau (schwaches Geo-Signal); ein Nicht-Geo-Begriff überstimmt eine Ausdehnung nach der Regel vom 23.11. nur bei Statistikämtern, der Begriff allein verbirgt ihn also nicht | **umgesetzt:** `bibliothekenstatistik` und `*bibliothekenstatistik` in `not_geo_terms` (wirkt ohne Ausdehnung); W1 hält solche Funde aus dem Stapel. Ob bestimmte Begriffe auch eine Ausdehnung überstimmen sollen: F14 |
| 04 | Identitas „Katzen – Verteilung pro Gemeinde“, „Ziegen – Verteilung pro Kanton“ nicht verborgen | Herausgeber ist Nicht-Geo-Signal, ein Geo-Signal hält sie; vermutlich schwach (Ausdehnung) | **mit dieser Aufgabe:** schwache Geo-Signale halten auch keine Funde von Herausgebern in `not_geo_publishers` (wie bei Statistikämtern, §13g). Hält ein starkes Signal, fängt W2 sie vor der Veröffentlichung, und der Classify-Auszug zeigt das Signal |
| 05 | LfULG (govdata) weiter 228 `unknown_licence`; `dl-by-de/2.0` war nicht die Ursache | unbekannt; die wartende Angabe steht nur in Ottos Datenbank | **Folgeaufgabe:** der erste Lauf schreibt die Angaben in `lizenzangaben.md`; ist es eine Schreibweise nach §7, ordnet der Lauf sie selbst zu, sonst stuft Otto ein |
| 06 | Gemeindefinanzen („Auszahlungen …“, „Einzahlungen …“) und „[BfTMAP] KOPIE MItarbeiter als Dienst“ unter „Optical imagery“ | Kategorie aus INSPIRE-Thema `oi`, EU-Thema oder einem Schlagwort wie `DOP`; welches, zeigt nur die Datenbank | **Folgeaufgabe** mit den Signalen aus `warnzeichen.md` (W4, W5 zeigen die Belege der Kategorie); bis dahin hält W4/W5 neue solche Funde draußen |

**Empfehlung (F9):** 01, 03, 04 mit dieser Aufgabe (je eine Zeile Regeldaten bzw. eine Bedingung in `geodata.py`, mit Tests); 02 mit dem ersten Lauf prüfen; 05 und 06 als Folgeaufgabe „Arbeite die offenen Harvest-Befunde ab“, sobald der erste Lauf die Daten ins Repo gelegt hat. Jede Änderung an R-G prüft Otto wie beschlossen über den Classify-Auszug, jetzt im Laufordner statt im Terminal.

## 13. Änderungen im Code

| Stelle | Neu oder geändert |
|---|---|
| `scripts/harvest-cycle.ps1` | Ablauf §3, `-Install`, Fehlerfälle §10; ruft nur `git`, `gh`, `docker`; wertet nur Exit-Codes aus; Pause als Erfolg, Fehlerzeile, Branch mit Uhrzeit, Aufräumen gescheiterter Draft-PRs (§22) |
| `backend/earthx/catalog/migrations/037_link_check.sql` (neu) | Tabelle `earthx_link_check`, Zustand `link_hidden` |
| `backend/earthx/catalog/link_checks.py` (neu) | Auswahl der fälligen Links (§4a), Ergebnisse speichern, Schutz (§4c), Verbergen und Zurückholen |
| `backend/earthx/discovery/linkcheck.py` (neu) | Prüfung einer Seite (§4, rein) und Lauf über `open_source_gateway` mit Budget; Muster; Befehl `python -m earthx.discovery.linkcheck` |
| `backend/catalog/linkcheck.yaml` (neu) | Schwellen, Budget, Fehler- und Anmelde-Wörter |
| `backend/earthx/gateway/client.py` | Antwort mit der Adresse nach den Weiterleitungen (A17) |
| `backend/earthx/catalog/listing_store.py` | `link_hidden` wie `published` bei U1, „bei der Quelle weg“, Rücknahme einer Regel |
| `backend/earthx/discovery/cycle.py` (neu) | Unterbefehle `spellings`, `decide`, `summary` für den Dienst `harvest-cycle`; Regeln §6; Laufdateien und `befunde.md` §9; Bereinigung |
| `backend/earthx/discovery/flags.py` (neu) | Warnzeichen §5, rein; liest `flags.yaml` |
| `backend/earthx/catalog/entry_files.py` | `dump_yaml`: der einzige Schreiber von YAML, ohne Anker und Aliase, liest sein Ergebnis mit dem strengen Lader zurück (§22) |
| `backend/earthx/discovery/harvest.py` | Exit-Code 75 (`EXIT_PAUSED`) für eine planmäßige Pause (§22) |
| `backend/earthx/discovery/report.py` | Warnzeichen vor der Stichprobe; `excluded_entries` vorbelegt; `why: new_spelling`; Classify-Auszug als Datei in einem Durchgang mit dem Bericht (A14) |
| `backend/earthx/catalog/approvals.py` | Felder `decided_by`, `excluded_entries`, `check`; Prüfung und `publish` §6 |
| `backend/earthx/catalog/licences.py` | lädt `spellings.yaml` zusätzlich |
| `backend/earthx/discovery/geodata.py`, `backend/catalog/geodata.yaml` | §12 nach F9 |
| `backend/catalog/flags.yaml`, `licenses/spellings.yaml` (neu) | Daten |
| `docker-compose.yml` | Dienst `harvest-cycle` (Profil `harvest`, eingebunden `approvals/`, `docs/harvest/`); die Regeldaten `flags.yaml`, `approval_rules.yaml`, `linkcheck.yaml` je Dienst als schreibgeschützter Mount nach `/app/catalog/` (§22 Fix 2) |
| `README.md`, `backend/catalog/approvals/README.md` | Doppelklick statt Befehlsliste; die Befehle bleiben für Hand-Läufe |

Importregeln unverändert: `discovery` importiert nur `adapters`, `catalog` und `gateway` [P, `.importlinter`].

## 14. Tests

Ohne Netz, synthetische Fixtures, Transport-Attrappe am `Gateway` (wie M5-19, M5-20):

- **Linkprüfung:** `200` mit Titel im Text, nur in `<title>`, nur in `og:title`, nur im JSON-LD, nur die Kennung; Titel fehlt → `no_title`; Startseite nach Weiterleitung, Fehlerseite mit `200`, Anmeldeseite → durchgefallen; `404`, `410`; `429`, `5xx`, Timeout → nicht prüfbar; Weiterleitung auf anderen Host besteht mit Titel; `robots.txt` verbietet → kein Abruf; nicht HTML; zu groß; Muster mit `{id}` und `{x}`; zweckfremd: Link auf private Adresse (Gateway lehnt ab), leerer Titel, Titel nur aus Satzzeichen, Kennung kürzer als 6 Zeichen zählt nicht.
- **Sichtbarkeit:** `publish` nur mit bestandener, ungeschützter Prüfung der aktuellen Adresse; Fehlschlag verbirgt (`link_hidden`), Inhalt bleibt; bestanden holt zurück; nicht prüfbar ändert nichts; Schutz je Host und Muster an der Grenze (19/20 Links, 24/25 %); Rotation nach 30 Tagen; Budget; `link_hidden` bei Sperrliste, Rücknahme einer Freigabe, Rücknahme einer Regel und „bei der Quelle weg“ wie `published`.
- **Warnzeichen:** jedes W einzeln und nicht bei ähnlichen Wörtern („Alarm“, „Testament“ trifft `test` nicht als ganzes Wort); `cleared` hebt auf; Fund mit Warnzeichen nie in der Stichprobe.
- **Freigabe nach Regeln:** jede Bedingung aus §6 einzeln an der Grenze; `pending` statt `rejected`; `excluded_entries` wird nicht veröffentlicht und bleibt `in_review`; alte Dateien ohne neue Felder laden; `decided_by: rules` ohne `check` ist Ladefehler; Fingerabdruck anders → nichts.
- **Schreibweisen:** S1–S3 je mit Treffer und Fast-Treffer (ohne Version, NC statt BY, zwei Lizenzen, Zusatztext, K6-Ziel, amtliches Werk); doppelte Zuordnung → Ladefehler; Zeile löschen → Einträge unsichtbar (A23).
- **Befundliste:** neuer Befund, bleibender Befund (ein Eintrag, Datum fortgeschrieben), weggefallener Befund abgehakt; Abschnitt von Hand bleibt unverändert; Bereinigung (Signaturparameter, SHA-256, Umgebungswerte).
- **§12:** Destatis-Steuerstatistik verborgen, `PRTR_Betriebsstaetten_RLP` gehalten; „Bibliothekenstatistik“ verborgen; Identitas mit nur schwachem Signal verborgen; veröffentlichte Zeile wird `not_geodata`.
- **Ein Lauf als Ganzes (Fix 1, §22):** `tests/integration/test_cycle_run.py` führt die Python-Schritte in der Reihenfolge des Skripts nacheinander aus (`sources`, `harvest` je Quelle, `spellings`, `grants`, `report` je Quelle, Linkprüfung als Probelauf, `decide`, `summary`), zweimal am selben Tag, mit einer Quelle, die pausiert, und Schreibweisen, die mehrfach vorkommen; ein Test hält die Reihenfolge gegen den Text des Skripts.
- **Container (Fix 2, §22):** `tests/test_harvest_container_files.py` baut je Dienst des Profils `harvest` den Baum nach, den Dockerfile und Compose ergeben (`tests/container_tree.py`), und prüft, dass jeder Pfad unter `catalog/`, den ein geladenes Modul nennt, dort liegt; `tests/integration/test_harvest_container_steps.py` startet die Schritte in diesem Baum als eigene Prozesse gegen die Testdatenbank.
- **Skript** (als Text, wie `test_harvest_report_script.py`, und mit `docker`-/`gh`-/`git`-Attrappen, soweit ohne PowerShell möglich): nur ASCII; Abbruch bei schmutzigem Checkout; `git push` und `gh pr merge` nur nach den Prüfungen; `--merge` (kein Squash, kein Rebase); kein `--admin`, kein `--force`; Ausgaben nur nach `..\earthx-ausgaben\` oder in die Pfade des Commits; nie `.github/`. Ist `pwsh` in der Sitzung nicht vorhanden, prüft der Test die Syntax nicht; das steht im PR.

## 15. Nachträge in Dokumenten

- **In diesem PR:** `adr/0033` (Kopf, §8.5 neu, §11, §16 F1 neu), Entscheidungslog (eine Zeile am Ende), `docs/harvest/befunde.md` (erste Fassung).
- **Schnitt (F11 = 1):** Teil 1 in #408: Plan, Nachträge, Migration 037, Linkprüfung mit Sichtbarkeit und Schutz, Gateway-Feld, Freigabedatei-Felder, Warnzeichen, Schreibweisen, Regeldaten §12. Teil 2: Skript, `cycle.py` (Freigabe nach Regeln, Laufdateien, Befundliste), Compose-Dienst, README.
- **Im Bau-PR:** README (Abschnitt „Geerntete Einträge freigeben“), `approvals/README.md`, M5-20 §16 (Verweis auf den Doppelklick), Nachtrag zu `adr/0025` §6.5 und M5-20 A13 („das Skript pusht nie“ gilt nicht für `harvest-cycle.ps1`, Otto 24.11.2026).

## 16. Risiken und Grenzen

- **Linkprüfung ist keine Inhaltsprüfung:** Sie findet tote Links und falsche Seiten, nicht falsche Lizenzen an richtigen Seiten. Eine Seite, die Titel oder Kennung nur zurückspiegelt (z. B. eine Suchseite „keine Treffer für …“), kann bestehen; die Fehler-Wörter in `<title>` fangen den häufigsten Fall. Das Recht kommt weiter aus Ottos Einstufung und den Regeln; die Pipeline-Fehler fangen Warnzeichen, Schwellen und die nachgelagerte Stichprobe.
- **Seiten mit Inhalt per Skript** fallen durch, wenn auch `<title>`, Meta-Angaben und JSON-LD den Titel nicht nennen. Bei einem ganzen Muster greift der Schutz (§4c); der Probelauf zeigt es vor der ersten Wirkung.
- **Viele Anfragen an fremde Hosts:** rund 10⁵ beim ersten Lauf, danach rund 1/30 des Bestands je Tag Abstand zwischen den Läufen. Takt und `robots.txt` gelten; ein Host, der sich beschwert, kommt in `hosts.yaml` mit größerem Abstand.
- **Warnzeichen erzeugen Fehlalarme**, z. B. „Verkehrsstatistik mit Zählstellen“. Sie kosten nur Wartezeit; `cleared` hebt sie auf.
- **Repo wächst** je Lauf um die Laufdateien (geschätzt 50–150 KB [A]).
- **CI-Zeit:** Der PR berührt `backend/`, also läuft die volle Backend-Suite (rund 15–25 min [A]).
- **Haftung:** liegt nach Ottos Entscheidung bei Otto; das Skript handelt mit seinem `gh`-Zugang.
- **PR-Größe:** Der Bau liegt deutlich über dem Richtwert von 400 Zeilen (Schätzung mit Tests 1 800–2 400 [A]); Schnitt in F11.

## 17. Ausblick (nicht Teil dieser Aufgabe)

Ein Klassifikator, der aus Ottos Entscheidungen lernt (Häkchen der Stichproben, `cleared`, `blocked.yaml`, Änderungen an `geodata.yaml`), könnte Warnzeichen gewichten und Nicht-Geodaten besser erkennen. Die Daten dafür sammeln die Laufdateien ab jetzt. Eigene Aufgabe mit ADR, frühestens nach einigen Wochen automatischer Läufe.

## 18. Fragen an Otto — beantwortet am 24.11.2026

**Antworten (Otto, 24.11.2026):** F1, F4–F11 je **1**. F2 und F3 ersetzt durch den Zusatz „jeder Eintrag erst nach bestandener Prüfung seines eigenen Links“ (§4–§4d, §18a). Branch-Schutz prüft Otto.

**F1 — Checkout für den Lauf?**
1. Dein Checkout; Abbruch, wenn er ungesicherte Änderungen hat; sonst Wechsel auf `main` (dein Branch bleibt) **(Empfehlung)**
2. Ein eigener Checkout `..\earthx-harvest\` nur für den Lauf (eigene `.env`, eigenes Compose-Projekt, also eine zweite Datenbank)
3. Wie 1, aber auch ungesicherte Änderungen mit `git stash` zur Seite legen

**F2 — Wie viele Linkfehler in der Stichprobe von 30 lassen einen Stapel noch zu (§6 Punkt 2)?**
1. Höchstens 1; unter 10 prüfbaren keiner; höchstens ein Drittel nicht prüfbar **(Empfehlung)**
2. Keiner
3. Höchstens 3 (10 %)

**F3 — Neuer Host im Stapel (§4)?**
1. Je neuem Host wird ein Eintrag geprüft (höchstens 50 Hosts je Lauf); bestanden macht den Host bekannt; Funde auf ungeprüften oder durchgefallenen neuen Hosts warten **(Empfehlung)**
2. Nur die Stichprobe zählt; ein neuer Host ohne Eintrag in der Stichprobe gilt als bekannt
3. Neue Hosts warten immer, bis du sie in `hosts.yaml` einträgst

**F4 — Warnzeichen (§5)?**
1. W1–W7 wie in §5, Wörter in `flags.yaml`, Fehlalarm über `cleared` **(Empfehlung)**
2. Nur W1, W2 und W5
3. W1–W7 und zusätzlich jeder Fund ohne Fußabdruck mit Ortsangabe nur aus dem Herausgeber

**F5 — Neue Schreibweisen einer eingestuften Lizenz (§7)?**
1. S1–S3 nach den Kriterien in §7, nur Standardlizenzen, eigene Datei `spellings.yaml` **(Empfehlung)**
2. Nur S1 (Adressen) und S2 (Kennungen); Freitexte immer von dir
3. Keine automatische Zuordnung; die Pipeline schlägt nur vor

**F6 — Obergrenze für eine automatische Freigabe (§6 Punkt 4)?**
1. Höchstens 5 000 Einträge und 25 % der schon veröffentlichten der Quelle (mindestens 200); darüber wartet der Stapel auf dich **(Empfehlung)**
2. Keine Obergrenze
3. Höchstens 1 000 Einträge

**F7 — Erster Lauf?**
1. Probelauf: alles wie geplant, aber jede Freigabedatei bleibt `pending` mit dem Ergebnis, das die Regeln ergeben hätten; du siehst im Repo, wie die Linkprüfung bei den Quellen greift; ab dem zweiten Lauf automatisch **(Empfehlung)**
2. Gleich automatisch

**F8 — Laufdateien im Repo (§9)?**
1. Je Lauf ein Ordner `docs/harvest/laeufe/<Tag>/`, alle bleiben **(Empfehlung)**
2. Nur der jeweils letzte Lauf (der Ordner wird überschrieben; ältere nur in der Git-Geschichte)
3. Neben die Freigabedateien in `backend/catalog/approvals/`

**F9 — Befunde vom 24.11. (§12)?**
1. 01, 03, 04 mit dieser Aufgabe; 02 mit dem ersten Lauf prüfen; 05, 06 als Folgeaufgabe aus der Befundliste **(Empfehlung)**
2. Alle sechs als Folgeaufgabe
3. Alle sechs mit dieser Aufgabe (05 und 06 dann ohne Daten, nur mit Vermutungen)

**F10 — Lauf, der nach dem Anlegen des Branches scheitert (§10)?**
1. Laufdateien mit `fehler.log` committen, pushen, Draft-PR öffnen, nicht mergen; Befund in der Liste **(Empfehlung)**
2. Nur lokal unter `..\earthx-ausgaben\` und im Fenster; Branch bleibt lokal

**F11 — Schnitt (höchstens zwei PRs)?**
1. PR 1 (dieser): Plan und Nachträge, danach die Backend-Bausteine (Freigabedatei, Warnzeichen, Schreibweisen, Linkprüfung, §12). PR 2: Skript, Freigabe nach Regeln, Laufdateien, Befundliste, README **(Empfehlung)**
2. PR 1 nur Plan und Nachträge; PR 2 der ganze Bau (rund 2 000 Zeilen)

## 18a. Zusatz Otto (24.11.2026) und neue Fragen

**Zusatz (umgesetzt in §4–§4d, §6, §10, §14):** Prüfung jedes Links statt nur der Stichprobe; Bestehen nach drei Punkten; Fehlschlag unsichtbar und nach Muster in der Befundliste; ganze Muster, die durchfallen, gesondert untersucht (§4d); Bestand beim ersten Lauf geprüft und bei Fehlschlag verborgen, nicht gelöscht; danach rotierend etwa einmal im Monat; Laufzeit geschätzt (§4b); Schutz je Host und Muster (§4c); Bestellung, Konto, kostenpflichtig und „auf Anfrage“ weiter gelistet.

**Probelauf (F7 = 1, präzisiert):** Der erste Lauf prüft im Budget und schreibt die Ergebnisse in `earthx_link_check`, verbirgt aber nichts und gibt nichts frei: Freigabedateien bleiben `pending`. Die Laufdateien zeigen je Host und Muster: Links, bestanden, durchgefallen nach Grund, nicht prüfbar, Schutz ja/nein, was verborgen und was freigegeben würde, dazu die Tabelle Links × Abstand aus §4b. Ab dem zweiten Lauf wirken die Regeln; Ergebnisse des Probelaufs unter 30 Tagen gelten weiter.

**F12 — GovData-Katalogseiten, die `robots.txt` sperrt (§4d; rund die Hälfte der GovData-Einträge [A])?**
1. Bleiben ungeprüft: veröffentlichte bleiben sichtbar, neue warten; Befund oben. Für den Link gilt nach Möglichkeit der nächste Rang (Seite beim Anbieter), die Katalogseite nur zuletzt, wie heute **(Empfehlung)**
2. Prüfung über die CKAN-API der Quelle (`package_show`, schon mit `robots_exception` erlaubt): Datensatz mit Name und Titel vorhanden zählt als bestanden, wenn das Muster der Katalogseite von dir einmal im Browser bestätigt ist (§4d (a))
3. `robots_exception` auch für die Seiten von `www.govdata.de`, mit Beleg von dir

**F13 — Links mit `#/`-Pfad auf einen STAC-Browser (FSDI, §4d)?**
1. Geprüft wird die Collection der STAC-API auf demselben Host (Titel und Kennung im JSON); bestanden, wenn sie `200` liefert und Titel oder Kennung nennt **(Empfehlung)**
2. Der Link der FSDI-Funde wird ein anderer (z. B. der Viewer `map.geo.admin.ch` mit Ebene), mit derselben Frage dort
3. Sie fallen durch und bleiben unsichtbar, bis die Quelle eine prüfbare Seite liefert

Bis zu den Antworten auf F12 und F13 gilt der Schutz nach §4c: für diese Muster wird nichts verborgen und nichts Neues sichtbar.

**F14 — Nicht-Geo-Begriffe, die auch eine Ausdehnung überstimmen (§12, Befund 03)?** Heute überstimmt ein Begriff wie „Bibliothekenstatistik“ eine Ausdehnung nur bei Statistikämtern (Regel vom 23.11.); bei „Kanton Thurgau“ hält die Ausdehnung den Fund.
1. Neue Liste `strong_not_geo_terms` in `geodata.yaml` (zuerst `bibliothekenstatistik`, `bibliotheksstatistik`, `kriminalstatistik`, `corona`): sie verbergen auch bei Ausdehnung, nicht bei starken Signalen (Format, INSPIRE, Kategorie, Geo-Begriff); Prüfung über den Classify-Auszug **(Empfehlung)**
2. Nur Warnzeichen W1: solche Funde bleiben aus dem Stapel, schon veröffentlichte bleiben sichtbar
3. Jeder Nicht-Geo-Begriff im Titel überstimmt die Ausdehnung (breiter; „Statistik der Pegel“ würde verborgen)

## 18b. Antworten Otto (24.11.2026, dritte Runde)

- **F12 = 2:** Links auf die Katalogseite von GovData werden über die CKAN-API geprüft: bestanden, wenn ein Datensatz genau mit dem Namen aus dem Link existiert (`package_search`, je Anfrage bis zu 40 Namen, unter der `robots_exception` der Quelle). Die Prüfart ist eine **Einstellung der Quell-Datei**, kein Code:

  ```yaml
  catalog_page_check:
    via: api            # page (Standard) oder api (nur CKAN mit catalog_page)
    form_confirmed_on: null
  ```

  - **Adressform:** `catalog_page` in der Quell-Datei, wie bisher. Sie geht in die Extraktor-Version ein [P, `extract.py`]; nach einer Änderung baut der nächste Harvest die Links ohne Anfrage neu.
  - **Bestätigung:** Die API zeigt nur, dass der Datensatz existiert, nicht dass die Adresse zu seiner Seite führt. Deshalb fragt der Lauf die API erst, wenn `form_confirmed_on` den Tag nennt, an dem Otto die Form im Browser geprüft hat. Bis dahin sind diese Links `unchecked` (`form_unconfirmed`), ihre Einträge also unsichtbar.
  - **Stand:** `www.govdata.de` antwortet seit dem Nachmittag des 24.11. nicht (Otto). Sobald Otto die drei Formen geprüft hat: `catalog_page` auf die richtige Form setzen, `form_confirmed_on` auf den Tag.
- **Ungeprüft heißt unsichtbar:** Veröffentlichte Einträge mit ungeprüftem Link bleiben nicht sichtbar (§4, §4a). Umgesetzt als: sichtbar nur mit bestandener, ungeschützter Prüfung des aktuellen Links; der Zustand heißt deshalb `link_hidden` statt `link_failed`.
- **Offen bleiben F13 und F14** (§18a).

## 18c. Antworten Otto (24.11.2026, vierte Runde)

- **F13 = 1:** Links auf die Seite einer Collection im STAC-Browser der FSDI (`…/browser/index.html#/collections/<id>`) werden über die Collection geprüft, die der Browser anzeigt: bestanden, wenn `<endpoint>/collections/<id>` mit dieser `id` antwortet. Dieselbe Einstellung wie bei GovData (`catalog_page_check` mit `via: api`), jetzt auch für STAC-Quellen. Die Adressform gilt als bestätigt: Otto hat am 21.11.2026 die 30 Links der Stichprobe von Stapel 1 geöffnet, alle in Ordnung (`form_confirmed_on: 2026-11-21`).
- **F14 = 1:** Liste `strong_not_geo_terms` in `geodata.yaml`, kurz, jede Zeile mit dem Fund, der sie verlangt hat: `bibliothekenstatistik`, `bibliotheksstatistik`, `kriminalstatistik`, `corona`. Sie verbergen einen Fund auch gegen die schwachen Geo-Signale (Ausdehnung, Herausgeber), nie gegen ein starkes (Format, INSPIRE, Kategorie, Geo-Begriff). Befund 03 damit erledigt, 02 zum Teil.
- **A18 angenommen.**
- **Offen:** Ottos Browsertest der GovData-Adressformen (`www.govdata.de` war am 24.11. nicht erreichbar); bis dahin bleiben GovData-Katalogseiten ungeprüft und unsichtbar.

## 19. Auslegungen (gelten, wenn Otto nicht widerspricht)

- **A1** Quellen: alle mit `enabled: true` in `backend/catalog/sources/`, Reihenfolge nach `dedupe_rank`, dann ID. Ein Lauf je Quelle wie bisher (CKAN: 400 Seiten, ein voller Durchgang über mehrere Läufe); `--full` und `--reextract` nur von Hand, weil der Harvest veraltete Extraktor-Versionen selbst neu auswertet [P].
- **A2** Scheitert der Harvest einer Quelle, entfällt ihr Bericht in diesem Lauf; die anderen laufen weiter.
- **A3** Zweiter Start während eines Laufs: Meldung „Ein Lauf läuft schon“, Ende.
- **A4** Standby wird für die Dauer des Laufs verhindert (`SetThreadExecutionState`); der Bildschirm darf aus.
- **A5** Im Protokoll unter `..\earthx-ausgaben\` steht die volle Ausgabe; ins Repo nur das Bereinigte (§9).
- **A6** `decided_by` nennt eine Rolle (`rules`, `otto`), keinen Namen.
- **A7** `excluded_entries` hält nur Einträge zurück, nie Regeln; `excluded_rules` bleibt Otto.
- **A8** Commit-Nachrichten und PR-Titel englisch, Laufdateien deutsch.
- **A9** `harvest-grants` läuft in jedem Lauf (Anwendung von `grant-to-all.yaml`).
- **A10** Offene PRs früherer Läufe bleiben offen und stehen in der Befundliste. **Ausnahme (Otto, 24.11.2026, §22):** Draft-PRs gescheiterter Läufe (Titel „Harvest run … (failed)“, Branch `harvest/<Tag>…`) schließt der nächste Lauf selbst mit einem Kommentar und löscht ihre Branches; sonst schließt der Lauf keinen PR. **Zweite Ausnahme (Otto, 27.11.2026, §22b.5):** ein eigener PR eines früheren Laufs mit rotem Pflicht-Check.
- **A11** Höchstens 90 min Warten auf die Checks; danach wie rot.
- **A12** Nach dem Merge wird der Branch gelöscht (`--delete-branch`); bei einem Fehler bleibt er.
- **A13** Das Skript schreibt nur `backend/catalog/approvals/`, `backend/catalog/licenses/grants/`, `backend/catalog/licenses/spellings.yaml`, `backend/catalog/candidates/` (Nachtrag 25.11.2026, M5-20 PR 2) und `docs/harvest/`; es ändert nie `terms.yaml`, `geodata.yaml`, `flags.yaml`, `blocked.yaml`, `sources/` oder `.github/`.
- **A14** Der Classify-Auszug entsteht im selben Durchgang wie der Bericht, damit die Ableitung nur einmal läuft; `harvest-report.ps1 -Classify` bleibt für Hand-Läufe.
- **A15** Kein PR, wenn der Lauf weder einen neuen Stapel noch einen neuen oder erledigten Befund hat.
- **A16** Die Ergebnisse der Linkprüfung liegen nur in Postgres (`earthx_link_check`); Git hält Regeln und Schwellen (`backend/catalog/linkcheck.yaml`), die Laufdateien Zahlen und Beispiele. Verbergen braucht keine Freigabe (`adr/0033` §4: Entfernen nie), Zurückholen eines schon freigegebenen Eintrags mit unverändertem Inhalt auch nicht.
- **A17** Das Gateway liefert die Adresse nach den Weiterleitungen als neues Feld `url` der Antwort; sonst ändert sich am Gateway nichts.
- **A18** (angenommen, Otto 24.11.2026) Für den Schutz (§4c) zählt „ohne Antwort“ (Timeout, keine Verbindung, `429`, `5xx`, unlesbare API-Antwort) wie ein Fehlschlag. Sonst verschwände mit „ungeprüft heißt unsichtbar“ jeder Eintrag eines Hosts, der gerade ausfällt (wie `www.govdata.de` am 24.11.). Ein geschützter Host behält seine sichtbaren Einträge bis zum nächsten Lauf; `robots.txt` und eine unbestätigte Adressform schützen nicht.

## 20. Umsetzung Teil 1 ([#408](https://github.com/oscipal/earthX/pull/408)), Stand 24.11.2026

- **Linkprüfung jedes Eintrags (§4–§4c):** Migration 037 (`earthx_link_check`, Zustand `link_hidden`); `catalog/link_checks.py` (fällige Links nach Dringlichkeit, Ergebnisse, Schutz je Host und Muster, Verbergen und Zurückholen, Zählung im Probelauf); `discovery/linkcheck.py` (Prüfung einer Seite, Muster, Lauf über `open_source_gateway` mit Budget, Befehl `python -m earthx.discovery.linkcheck [--dry-run] [--minutes N]`); Regeln in `backend/catalog/linkcheck.yaml`. `publish` veröffentlicht nur Einträge mit bestandener, ungeschützter Prüfung der aktuellen Adresse, auch bei einer Freigabe von Hand. `link_hidden` wird wie `published` behandelt bei beschreibenden Änderungen, „bei der Quelle weg“, Rücknahme einer Regel und `revoked_on`.
- **Abweichungen beim Bau:**
  - Das Gateway kennt nur genau benannte Hosts. Eine Weiterleitung auf einen fremden Host (`doi.org` → Anbieter) lernt der Lauf in einer ersten Runde und prüft die betroffenen Links in einer zweiten Runde mit diesen Hosts (höchstens 200 je Lauf); die Allowlist bleibt genau, das Gateway wird nicht gelockert. Neu am Gateway nur das Feld `url` der Antwort (A17).
  - Ein Pfadwechsel des Links auf demselben Host lässt einen Eintrag nach U1 sichtbar; der neue Link ist dann ungeprüft und wird im nächsten Lauf vorrangig geprüft (Priorität 1), bei Fehlschlag verborgen. Ein Hostwechsel geht wie bisher in die Prüfung und wird erst mit bestandener Prüfung sichtbar.
  - Befund 03 (§12): Der Begriff allein verbirgt den Thurgauer Fund nicht, weil die Ausdehnung ihn hält; Frage F14.
- **Freigabedatei:** `decided_by` (`rules`, `otto`), `excluded_entries`, je Eintrag der Stichprobe `check` (Ergebnis, Grund, Status, Zielhost, `licence_seen`); `decided_by: rules` nur mit `check` an jedem Eintrag. Ältere Dateien laden unverändert.
- **Warnzeichen W1–W7 (§5):** `discovery/flags.py`, `backend/catalog/flags.yaml` mit `cleared`; der Bericht lässt Funde mit Warnzeichen aus der Stichprobe, schreibt sie in `excluded_entries` und listet sie je Code mit Beispielen.
- **Schreibweisen (§7):** `discovery/spellings.py` (S1–S3, nur Standardlizenzen aus `grant-to-all.yaml` mit SPDX-Kennung oder Adresse eines Lizenzgebers), `licenses/spellings.yaml` wird beim Laden des Katalogs mitgelesen und zählt im Fingerabdruck; `terms.yaml` bleibt unberührt.
- **Regeldaten (§12):** 01 und 04 umgesetzt, 03 teilweise (F14).
- **Für Hand-Läufe bis Teil 2:** Compose-Dienste `harvest-linkcheck` und `harvest-spellings` (Profil `harvest`). Wichtig: Ab dem Merge von Teil 1 macht eine Freigabe nur Einträge mit bestandener Prüfung sichtbar; vor einer Freigabe von Hand also `docker compose run --build --rm harvest-linkcheck` laufen lassen.
- **Nach dem Review (Subagent, 24.11.2026):** Ergebnisse, Schutz und Verbergen in einer Transaktion (ein Ergebnis ist nie ungeschützt sichtbar, ein abgebrochener Lauf hinterlässt keins); eine Kennung, die im Link selbst steht, zählt nur im Text, `<title>` und JSON-LD der Seite, nicht in `canonical` oder `og:url` (eine App spiegelt dort jede Adresse); Rücknahme einer Schreibweise über `withdrawn_on`, und `spellings.yaml` nimmt nur Standardlizenzen an; W6-Funde stehen im Bericht nur mit Kennung, ohne Titel und Link; Tests für `link_hidden` bei `revoked_on` und „bei der Quelle weg“; Grenze des Schutzes bei Rotation in §4c.
- **Nicht in Teil 1** (Teil 2): `harvest-cycle.ps1`, Freigabe nach Regeln (`cycle.py decide`), Laufdateien und Fortschreiben von `befunde.md`, `licence_seen` befüllen, Classify-Auszug als Datei, README.
- **Dritte Runde (Otto, 24.11.2026, §18b):** `catalog_page_check` in den Quell-Dateien (GovData: `via: api`, `form_confirmed_on: null`); Prüfung der Katalogseiten über `package_search` parallel zu den Seiten; ungeprüfte und nie geprüfte veröffentlichte Einträge werden verborgen (`link_hidden`); der Schutz zählt Hosts ohne Antwort mit (A18); `harvest.source_policy` öffentlich, damit die Prüfung dieselbe Regel für den Katalog nutzt wie der Harvest.
- **Vierte Runde (Otto, 24.11.2026, §18c):** F13 (`_collection_round`, `catalog_page_check` auch für STAC, `fsdi-stac.yaml`), F14 (`strong_not_geo_terms`), A18 angenommen. Teil 1 fertig.

## 21. Umsetzung Teil 2, Stand 24.11.2026

- **`scripts/harvest-cycle.ps1`** (ASCII, PowerShell 5.1): Ablauf §3 mit `-Install` (Verknüpfung „EarthX Harvest“), Sperrdatei, Standby aus, Docker-Start, Branch `harvest/<Tag>[-n]`, Harvest je freigegebener Quelle nach Rang, Schreibweisen und Freigaben je Herausgeber, Bericht mit JSON-Zahlen und Classify-Auszug je Quelle, Linkprüfung, Freigabe nach Regeln, Laufdateien, drei Commits, Push, PR, Warten auf die vier Pflicht-Checks (Namen wie in `ci.yml`, höchstens 90 min), `gh pr merge --merge --delete-branch`, `git pull`, `docker compose up -d --build`. Fehlerfälle nach §10; nach dem Anlegen des Branches Draft-PR mit `fehler.log` (F10 = 1).
- **`discovery/cycle.py`:** `sources` (Reihenfolge nach `dedupe_rank`), `decide` (Regeln aus `backend/catalog/approval_rules.yaml`, Linkprüfung der Stichprobe in `check`, `decided_by: rules`; im Probelauf bleibt alles `pending`), `summary` (Laufdateien §9, Befundliste mit Markierungen, Text des PR, Zeile fürs Fenster), `clean` (Signatur-Parameter, SHA-256, Mail-Adressen, Umgebungswerte).
- **JSON-Zahlen der Schritte:** `--json` an `report`, `linkcheck` und `spellings`; sie liegen nur im Laufordner außerhalb des Repos.
- **Compose:** Dienst `harvest-cycle` (Profil `harvest`).
- **Nachträge:** `adr/0025` §6.5 und M5-20 A13 (das Skript pusht), M5-20 §16 (Doppelklick als Regelfall), README, `approvals/README.md`.
- **Abweichungen:**
  - A14: Der Classify-Auszug kommt aus einem zweiten Aufruf `harvest-report --classify` je Quelle, nicht aus demselben Durchgang wie der Bericht. Die Dubletten-Gegenüberstellung von `--classify` gibt es nur dort; die Ableitung läuft deshalb zweimal (Zeit, keine Anfrage an eine Quelle).
  - A15 vereinfacht: Ein Lauf ohne neue Datei unter `backend/catalog/` legt trotzdem seine Laufdateien an, also immer einen PR. Das hält jeden Lauf im Repo nachvollziehbar.
  - Probelauf (F7): erkannt daran, dass `docs/harvest/laeufe/` noch keinen Ordner hat.
- **Nach dem Review (Subagent, 24.11.2026):** `Lines` gibt sein Array nie entpackt zurück (sonst brach jeder saubere Checkout ab, und aus PR 412 wurde PR 4); stderr bleibt aus den Daten; `decide` und `summary` lesen die eingebundenen Freigabedateien (`--approvals /approvals`), nicht die Kopie im Image; eine gescheiterte Linkprüfung hält den Lauf nicht an, sie wird Befund `LINKPRUEFUNG`; nur `pass` zählt bei den Pflicht-Checks (nicht `skipping`); die PR-Nummer wird geprüft; `summary` läuft nach einem Fehler nicht ein zweites Mal; die Sperre entsteht atomar mit der Prozessnummer, eine verwaiste wird übernommen; `clean` nimmt auch lokale Pfade heraus, Schlüssel der Befunde werden bereinigt und einzeilig; `gh auth status` bei `-Install` ohne roten Fehler.
- **Nicht geprüft in der Sitzung:** Das Skript selbst. Die Sitzung hat keine PowerShell, und das Ausführen einer heruntergeladenen PowerShell wurde abgelehnt. Die Tests prüfen den Text (ASCII, Merge nur mit `--merge` nach grünen Pflicht-Checks, kein `--admin`/`--force`, Schreiben nur in den Laufordner, nur drei Pfade im Commit, Dienste im Profil `harvest`, Probelauf, Draft-PR im Fehlerfall). Der erste Lauf bei Otto ist der erste echte Test; er ist ein Probelauf.

## 22. Fix 1 nach Ottos erstem Probelauf (24.11.2026, Stufe A)

Ottos erster Lauf (Probelauf, Draft-PR [#413](https://github.com/oscipal/earthX/pull/413), Branch `harvest/2026-11-24`) brach nach dem Schritt `spellings` ab: `report failed: spellings.yaml: not valid YAML: an anchor is not allowed (line 8)`. Dazu kamen drei Mängel aus seinem Protokoll. Alle vier sind behoben; die Ursachen stehen hier, weil sie in Teil 2 niemand gesehen hat (der erste echte Lauf war der erste Test des Ganzen, §21 „Nicht geprüft“).

1. **Anker in `spellings.yaml`.** `discovery/spellings.py` schrieb mit `yaml.safe_dump`. PyYAML gibt jedem Objekt, das mehrfach vorkommt, einen Anker (`&id001`) und schreibt es danach als Alias (`*id001`). Alle neuen Zeilen eines Laufs teilten dieselbe `date` (`added_on`), also stand der Anker in der ersten, der Alias in der zweiten neuen Zeile. Der strenge Lader (`entry_files`, M5-13: „Anker und Aliase sind Fehler“) lehnt das ab; `harvest-report` lädt die Lizenzen und brach ab. Behoben mit `entry_files.dump_yaml` (Dumper mit `ignore_aliases`; das Ergebnis wird mit dem strengen Lader zurückgelesen, ein nicht lesbarer Text ist also schon beim Schreiben ein Fehler). `spellings` und die Freigabedateien (`report.dump_approval`, hatte schon einen eigenen Dumper) nutzen sie. **Alle Schreiber des Laufs geprüft:** `spellings.yaml` (war betroffen), `approvals/*.yaml` (ohne Anker, jetzt über `dump_yaml`), `grants/*.yaml` (`dump_grants` schreibt von Hand, Texte als JSON-Zeichenketten, Anker nicht möglich), `docs/harvest/*` (Markdown und Text), `flags.yaml`, `geodata.yaml`, `place_names.yaml`, `terms.yaml`, `blocked.yaml` (Regeldaten, der Lauf schreibt sie nie, A13). Ein Test verbietet `yaml.dump` und `yaml.safe_dump` im ganzen Backend außerhalb von `entry_files.py`.
2. **Pause galt als Fehler.** `harvest` gab bei jedem Ergebnis außer `done` den Exit-Code 1 zurück, also auch bei `interrupted` mit `page_budget`; das Skript schrieb die Quelle in `quellen-fehler.txt`, und die Zusammenfassung meldete „Harvest gescheitert“. Jetzt gibt `harvest` bei einer planmäßigen Pause den Exit-Code **75** (`EXIT_PAUSED`, `EX_TEMPFAIL`) zurück, bei `done` 0, sonst 1. Das Skript wertet nur Exit-Codes aus: 0 und 75 sind Erfolg, der Bericht der Quelle läuft weiter, die Pause steht als Hinweis im Bericht des Laufs (`quellen-pause.txt`, Zeile im README), nicht als Befund und nicht in `fehler.log`. Stderr nativer Befehle zählt nie als Fehler: Ausgaben laufen durch `Text-Of` (ein leerer stderr-Eintrag, in Windows PowerShell 5.1 `System.Management.Automation.RemoteException`, wird zur leeren Zeile), nirgends wird `$?` oder der Text einer Ausgabe geprüft (ein Test hält das fest).
   - **A24 (Auslegung, gilt, wenn Otto nicht widerspricht):** Als planmäßige Pause zählen `page_budget`, `request_budget` und `rate_limited` (die Quelle bat um Ruhe, der Lauf behält seinen Platz) sowie der Start eines Laufs, den eine frühere Bitte um Ruhe verhindert (`SourceResting`). Alles andere, was einen Lauf früh beendet, bleibt ein Fehler: `robots` (braucht eine Ausnahme in der Quell-Datei), `upstream` (Quelle antwortet nicht), `host_resting` (Unterbrecher), `lease_expired`, `shape`. Die Menge steht als `PAUSE_REASONS` in `harvest.py`.
3. **Fehlermeldung mit Grund.** Jeder Schritt, der an einem Exit-Code scheitert, hängt die Zeile an, die sagt warum (`Reason`: die letzte Zeile der Ausgabe mit „failed“, „error“, „denied“ …, JSON-Logzeilen übersprungen, sonst die letzte Zeile; höchstens 240 Zeichen). Das Fenster, `lauf-fehler.txt` und damit `fehler.log`, der Text des PR und der Befund `LAUF` nennen sie, zum Beispiel „Bericht: Der Bericht von govdata ist gescheitert. Grund: report failed: spellings.yaml: not valid YAML: an anchor is not allowed (line 8)“. Das Repo bekommt sie bereinigt (`clean`), bis 500 Zeichen. Ein Fehler ohne eigene Meldung nennt die Zeile des Skripts. Der Fehler einer Quelle (`quellen-fehler.txt`) trägt Exit-Code und Grund.
4. **Zweiter Lauf am selben Tag.** (Seit Fix 2 trägt jeder Lauf die Uhrzeit, §22a.5: `harvest/<Tag>-<HHmm>`, `-<n>` in derselben Minute.) Titel des PR: „Harvest run <Tag> <HH:mm>“. Vorher (nach den Prüfungen, vor dem neuen Branch) schließt der Lauf **Draft-PRs früherer gescheiterter Läufe**: nur Drafts, nur mit Titel „Harvest run … (failed)“ und Branch `harvest/<Tag>[-…]`, mit dem Kommentar „Geschlossen vom naechsten Harvest-Lauf …“; `--delete-branch` löscht den Branch auf `origin`, danach den lokalen. Nichts davon hält den Lauf an. PRs ohne Draft (Checks rot, Merge abgelehnt) bleiben offen und stehen wie bisher in der Befundliste (A10).
5. **Test, der es gefunden hätte:** `backend/tests/integration/test_cycle_run.py` (§14). Mit dem alten `spellings.py` scheitert er am Schritt `grants` mit genau der Meldung von Otto (`an anchor is not allowed (line 8)`).

**Nicht geprüft in der Sitzung:** Auch dieses Mal das Skript selbst (keine PowerShell in der Sitzung); die Textprüfungen halten Exit-Codes, Reihenfolge, Fehlerzeilen, Branch-Namen und das Schließen der Drafts fest. Der nächste Lauf bei Otto bleibt ein Probelauf, solange `docs/harvest/laeufe/` auf `main` leer ist.

### 22a. Fix 2 nach Ottos zweitem Probelauf (24.11.2026, 22:30, Stufe A)

Ernte aller vier Quellen und Bericht von earth-search liefen, dann brach der Lauf ab: `Der Bericht von fsdi-stac ist gescheitert. Grund: report failed: flags.yaml: cannot be read as UTF-8 text (FileNotFoundError)`.

1. **Ursache.** Im Container liegt `catalog/` unter `/app/catalog` (`CATALOG_DIR` folgt dem Ort des Pakets). Das Dockerfile kopiert jede Datei einzeln (nie das ganze `catalog/`); `flags.yaml`, `approval_rules.yaml` und `linkcheck.yaml` stehen in keiner `COPY`-Zeile, und kein Dienst band sie ein. Die Tests von Teil 2 liefen auf dem Checkout, wo alle drei liegen. Dass der Bericht von earth-search lief, lag daran, dass `flags.yaml` erst geladen wird, wenn ein Stapel Funde zu prüfen hat; ohne Eintrag in Prüfung endet der Bericht vorher. Dieselbe Lücke hatten zwei weitere Schritte, die Otto noch nicht erreicht hatte: `harvest-linkcheck` (`linkcheck.yaml`, lädt beim Start) und `harvest-cycle decide` (`approval_rules.yaml`, lädt beim Start). Die Meldung selbst war irreführend (`cannot be read as UTF-8 text` für eine fehlende Datei).
2. **Behoben.** Was der Lauf aus dem Checkout liest, kommt über einen Mount (Otto, 24.11.2026): `harvest-report` bindet `flags.yaml`, `harvest-cycle` `approval_rules.yaml` und `flags.yaml` (das Modul des Berichts, das `cycle` importiert, nennt die Datei), `harvest-linkcheck` `linkcheck.yaml` je schreibgeschützt nach `/app/catalog/<Datei>` ein. Das Image wächst nicht um Regeln, die nur der Harvest liest. Weitere Änderungen:
   - `read_yaml` meldet eine fehlende Datei als `<Datei>: file not found`, nicht mehr als Kodierungsfehler.
   - `cleared` in `flags.yaml` darf fehlen oder leer sein (der übliche Zustand). Die Wörter und Schwellen bleiben Pflicht: eine fehlende oder leere `flags.yaml` gilt **nicht** als „keine Warnzeichen“, denn sonst käme alles durch (Grundsatz: im Zweifel wartet ein Fund).
   - `harvest-report` lädt die Warnzeichen beim Start wie Orte und Geodaten-Regel, nicht erst beim ersten Stapel: eine fehlende Datei zeigt sich auch bei einer Quelle ohne neue Funde.
   - `spellings` liest die vorhandenen Zeilen aus `--out` (dem Mount, in den es schreibt), nicht aus der Kopie im Image; beides war am Laufbeginn gleich, der Schritt liest jetzt aber, was er schreibt.
3. **Alle Dateien des Laufs gegen Dockerfile und Compose geprüft** (Quelle: die Pfad-Konstanten der geladenen Module und der Lauf der Schritte im nachgebauten Baum):

   | Schritt | liest | schreibt | im Container |
   |---|---|---|---|
   | `sources`, `harvest` | `sources/`, `hosts.yaml`, `datasets/`, `retired.yaml`, `categories.yaml`, `catalog_tags.yaml`, `glossary.yaml`, `place_names.yaml`, `geodata.yaml`, `regions.json`, `blocked.yaml`, `listed/` | Datenbank | Image (`COPY`), vollständig |
   | `spellings` | `licenses/` (`terms.yaml`, `grant-to-all.yaml`, `grants/`), `spellings.yaml` aus `--out` | `/out/spellings.yaml` = `backend/catalog/licenses/` | Image und Mount |
   | `grants` | `licenses/` | `/out` = `licenses/grants/` | Image und Mount |
   | Neubau der Images | | | holt `spellings.yaml` und `grants/` in die Kopie im Image, die `report` liest |
   | `report` | `licenses/`, `place_names.yaml`, `geodata.yaml`, `municipalities.json`, `regions.json`, `blocked.yaml`, **`flags.yaml`** | `/out` = `approvals/`, `/run/*.json` | Image; `flags.yaml` jetzt Mount |
   | `linkcheck` | `sources/`, `hosts.yaml`, **`linkcheck.yaml`** | Datenbank, `/run/linkcheck.json` | Image; `linkcheck.yaml` jetzt Mount |
   | `decide` | `/approvals`, **`approval_rules.yaml`**, `/run/report-*.json` | `/approvals/*.yaml`, `/run/decide.json` | Mount; `approval_rules.yaml` jetzt Mount |
   | `summary` | `/run/*`, `/approvals`, `/harvest/befunde.md` | `/harvest/laeufe/<Tag>/`, `befunde.md`, `/run/pr-body.md`, `/run/ergebnis.txt` | Mounts |
   | Git, PR, Merge | `backend/catalog/licenses`, `approvals`, `docs/harvest` | | nichts davon ist in `.gitignore` |

   Die vier Pflicht-Checks heißen in `.github/workflows/ci.yml` wie im Skript.
4. **Test, der es gefunden hätte.** `tests/container_tree.py` baut je Dienst den Baum nach, den Dockerfile (Stufe `app`, jede `COPY`-Zeile) und Compose (Mounts unter `/app`) ergeben, und startet darin den Einstieg des Dienstes als eigenen Prozess; dort zeigt `CATALOG_DIR` auf das `catalog/` des Baums. `tests/test_harvest_container_files.py` verlangt für jeden Dienst des Profils `harvest`, dass jeder Pfad unter `catalog/`, den ein geladenes Modul als Konstante nennt, im Baum liegt; ohne die Mounts schlagen drei Dienste mit der Liste der fehlenden Dateien fehl. `tests/integration/test_harvest_container_steps.py` lässt die Schritte `sources`, `spellings`, `grants`, `report` (mit `--classify`), `linkcheck --dry-run`, `decide`, `summary` und `harvest` (mit unbekannter Quelle, ohne Abruf) im Baum laufen, mit den Argumenten des Skripts, und löscht je eine Regeldatei, um die Meldung zu prüfen. **Grenze:** Das echte Image läuft nur im CI-Job `compose-topology`; ihn um die Schritte zu erweitern braucht eine Änderung an `.github/` und liegt bei Otto (Frage im PR).
5. **Branch-Name, Entscheidung Otto (25.11.2026): immer `harvest/<Tag>-<HHmm>`, auch wenn der Name frei ist.** Vorher nahm der erste Lauf eines Tages `harvest/<Tag>` und die Uhrzeit nur bei vergebenem Namen (§22.4). Das war so geplant, aber im Probelauf vom 24.11. nahm der zweite Lauf wieder `harvest/2026-11-24`, weil er #413 samt Branch vorher geschlossen hatte. Jetzt trägt jeder Lauf seine Uhrzeit; nur ein zweiter Lauf in derselben Minute hängt `-<n>` an. PR-Titel „Harvest run <Tag> <HH:mm>“ immer mit Uhrzeit. Das Aufräumen gescheiterter Drafts erkennt die Namen unverändert. Der CI-Job `compose-topology` bleibt unverändert (Otto: der Nachbau-Test genügt).
6. **Nicht geprüft in der Sitzung:** das Skript (keine PowerShell) und das echte Image (kein Docker). Offen beobachtet, nicht geändert: `gh pr checks --json` beendet sich laut Hilfe bei wartenden Checks mit 8; ob es bei einem roten Check mit 1 endet, ist hier nicht prüfbar. Endet es so, liest `Lines` die Ausgabe nicht (gibt `$null` zurück, das Skript behandelt es als „wartet“), und ein roter Check würde erst nach 90 min als nicht grün gemeldet. Folge wäre nur Wartezeit, kein falscher Merge. Otto sieht es am ersten Lauf mit rotem Check.

### 22b. Fix 4 nach dem zweiten Lauf vom 25.11. (27.11.2026, Stufe A)

Ottos zweiter Lauf am 25.11. (15:43, PR [#425](https://github.com/oscipal/earthX/pull/425), Branch `harvest/2026-11-25-1543`) scheiterte an der CI: `test_every_shipped_approval_loads_and_is_consistent` erwartete `approvals/2026-11-25-fsdi-stac.yaml` und fand `2026-11-25-fsdi-stac-2.yaml`. Der Branch hat drei Commits auf `main` vom Stand #418; der Lauf selbst hat alle Schritte durchlaufen.

1. **Eine Regel für den Namen der Freigabedatei.** `<Tag>-<Quelle>.yaml` für die erste Datei einer Quelle an einem Tag, ab der zweiten `<Tag>-<Quelle>-<n>.yaml` mit `n` ≥ 2 (ohne `-1`, ohne führende Null). `<Tag>` ist `created_on` der Datei, `<Quelle>` ihre `source_id`. Ein zweiter, dritter … Lauf am selben Tag ist der Normalfall (jeder neue Stapel einer Quelle ist ein Fund der Quelle, auch die Fortsetzung einer pausierten Ernte); wie der Ordner des Laufs (§9) trägt er die Nummer, nicht die Uhrzeit. Ursache des roten Tests: Der Schreiber (`report.write_files`) nummerierte schon, der Lader (`approvals.py`) ließ `-<n>` schon zu, aber nur der Test der ausgelieferten Dateien verlangte den Namen ohne Nummer; eine Prüfung, die beides zusammen sah, gab es nicht.
   - **Eine Stelle für die Regel:** `catalog/approvals.py` (`file_stem`, `file_number`, `next_file_stem`, `is_file_name`). Schreiber (`report`), Prüfung der Dateinamen für `decide` (`cycle`), Lader und Test nutzen sie.
   - **Der Lader prüft den Namen am Inhalt:** Tag = `created_on`, Quelle = `source_id`, Nummer nach der Regel; sonst Ladefehler („the name is …“). Neu ist das für eine Datei, deren `source_id` nicht zum Namen passt: sie wurde bisher still nie veröffentlicht (der Test `test_a_wrong_approval_publishes_nothing` hat es erwartet) und ist jetzt ein Ladefehler.
   - **Reihenfolge:** Von zwei Dateien einer Quelle am selben Tag hat die mit der höheren Nummer den höheren `batch_id` (die Stapel entstehen nacheinander); gleiche oder umgekehrte Reihenfolge ist ein Ladefehler. `load_approvals` gibt die Dateien nach Tag, Quelle, Nummer zurück (das Verzeichnis listet `-2` vor der Datei ohne Nummer, weil `-` vor `.` kommt). Über Tage und Quellen hinweg wird nichts verglichen.
   - **Der Schreiber nimmt die höchste Nummer + 1**, füllt nie eine Lücke (sonst bekäme ein neuerer Stapel eine kleinere Nummer als ein älterer). Eine Pflicht, dass die Nummern lückenlos sind, gibt es nicht: ein von Hand gelöschtes `-2` darf `catalog-load` nicht anhalten.
   - **Grenze der Reihenfolgeprüfung (Review, 27.11.2026):** Die `batch_id` zählt in Ottos Datenbank. Wird sie neu angelegt (`compose down -v`), beginnen die Nummern wieder bei 1; ein weiterer Lauf am Tag einer schon gemergten Datei mit höherem `batch_id` schreibt dann eine Datei, die der Lader ablehnt (Schritt Freigabe, CI rot), bis der Tag um ist. Die Prüfung bleibt (sie ist der Auftrag); nach einem Neuanlegen der Datenbank also nicht am selben Tag erneut ernten.
   - **Lange Quellkennungen:** Der Name darf nach der Kennung (bis 63 Zeichen, `sources.py`) noch `-<n>` tragen; ein Test mit einer Kennung der Höchstlänge hält das fest.
   - **Verworfen: Uhrzeit im Namen.** Der Name der Datei steht in der Datenbank (`approval_file`, Grabsteine, `revoked_on`); die bereits gemergten Dateien trügen dann zwei Formen. Mit der Nummer bleibt jede ausgelieferte Datei gültig; geprüft an allen sieben Dateien auf `main` und an der Datei `-2` aus #425.
   - **Quellkennungen auf `-<n>`** (etwa `feed-2`): die Nummer wird nur mit der `source_id` der Datei gelesen, die erste Datei von `feed-2` heißt `<Tag>-feed-2.yaml` und gilt nie als zweite Datei von `feed`. Kein bestehendes Quell-ID endet so.
2. **Test.** `tests/approval_checks.py` ist die Prüfung der ausgelieferten Dateien als eine Funktion (laden, Pflichtfelder, Name nach der Regel). `test_approvals.py` ruft sie für `backend/catalog/approvals/` auf, `test_cycle_run.py` für das, was drei Läufe am selben Tag hinterlassen: Lauf 1 als Probelauf (Dateien `pending`), Lauf 2 und 3 mit einer geänderten Fundmeldung der einen Quelle und der fortgesetzten Ernte der anderen, also je ein neuer Stapel derselben Quelle: `<Tag>-a`, `-a-2`, `-a-3` und `<Tag>-b`, `-b-2`, jeweils mit höherem `batch_id`, die späteren von den Regeln freigegeben. Mit der alten Prüfung (`name == <Tag>-<Quelle>.yaml`) scheitert dieser Test im zweiten Lauf mit `AssertionError: approvals/<Tag>-<Quelle>-2.yaml`, wie die CI. Dazu Einzeltests der Regel (gültige und ungültige Namen, Reihenfolge, nächste Nummer, Lücke, andere Tage und Quellen) und ein Test in `test_report.py`, dass das Verfahren des Berichts `-2` vergibt.
3. **„Bericht govdata …“ fehlte: Absicht, aber stumm.** Belege im Branch von #425 (`docs/harvest/laeufe/2026-11-25-2/`): `README.md` nennt „govdata: Harvest gescheitert: … Exit-Code 1. Grund: robots.txt: Ausnahme für ckan.govdata.de/api/3/action/ (nicht gebraucht; …)“, `fehler.log` dieselbe Zeile, `befunde.md` hat `QUELLE govdata` (seit 25.11.), und unter den Quellen des Laufs steht für govdata keine Zahl und kein Stapel (die der anderen drei schon). Das Skript sammelt nur Quellen mit Exit-Code 0 oder 75 in `$Harvested` und läuft den Bericht nur darüber; so ist es in §3 Schritt 5 und A2 vorgesehen. Gefehlt hat nur die Aussage im Fenster: die Ernte-Schleife schrieb den Fehler in `quellen-fehler.txt`, das Fenster sagte nichts, und die Schleife über die Berichte übersprang govdata ohne Zeile. Jetzt:
   - Fenster bei der Ernte: „Ernte govdata gescheitert: Der Harvest endete mit Fehler (Exit-Code 1). Grund: …“.
   - Fenster beim Bericht: „Bericht govdata uebersprungen: Ernte gescheitert (siehe oben), der Bericht entfaellt in diesem Lauf.“ (die Schleife läuft über alle Quellen, nicht nur die geernteten).
   - `README.md` des Laufs und Befund `QUELLE <Quelle>` schließen mit „Bericht übersprungen: ohne Ernte entfällt er in diesem Lauf.“
   - Nebenbei: `fehler.log` begann bei einem Quellenfehler mit der Zeile „keine“ (`run_error or "keine"` vor den Quellenfehlern); „keine“ steht nur noch, wenn nichts anderes drinsteht.
   - **Offen, nicht geändert:** Warum die Ernte von govdata am 25.11. um 15:43 mit `robots` stoppte, nachdem sie um 11:29 durchlief, steht nicht in den Dateien des Repos. Die Zeile der Ernte sagt „Ausnahme … nicht gebraucht“, also hat keine Anfrage die Ausnahme (`/api/3/action/`) berührt, und die Meldung nennt nur den Host, nicht den verweigerten Pfad. Die Ausgabe der Ernte liegt bei Otto unter `..\earthx-ausgaben\2026-11-25_1543\harvest-govdata.txt`. Die Sitzung fragt keine Quelle an (`adr/0002`). Frage F20 unten.
4. **#425 weiterverwenden oder schließen: schließen, und zwar vom nächsten Lauf.** Gründe: (a) Der Branch steht auf `main` vor #420 und #421; seither haben sich `linkcheck.yaml`, `not_a_licence.yaml`, `linkcheck.py`, `cycle.py`, `govdata.yaml` und `befunde.md` geändert. Die Läufdateien von #425 (`befunde.md` ist ein Auszug aus dem Lauf) widersprächen `main`, ein Merge wäre ein Konflikt, den jemand von Hand auflösen müsste. (b) Der Lauf wendete die Linkprüfung von vor Fix 3 an (404 geschützt, Linkformen ohne Prüfung über die Schnittstelle des Portals); sein „verborgen 10 450“ und seine Freigabe nach Regeln stammen aus diesem Stand und sind zwei Tage alt. (c) Es geht nichts verloren: Postgres behält die Stapel (12 und 10 sind offen), die Ergebnisse der Linkprüfung und was verborgen wurde; `report` schreibt für einen offenen Stapel, dessen Datei auf `main` fehlt, die Datei neu (`_has_file`), `propose` legt die Kandidaten an, deren Dateien auf `main` fehlen (sie zählen dann als neu; das kostet erneut die Prüfabrufe). Die neuen Dateien heißen dann `<neuer Tag>-fsdi-stac.yaml` usw. (d) Otto muss nichts tun: Eine Sitzung pusht nur auf ihren eigenen Branch, den Branch von #425 zu aktualisieren wäre also Handarbeit („Update branch“, Re-Run der Checks), und das Ergebnis wäre trotz (a) und (b) ein zwei Tage alter Lauf.
5. **Der nächste Lauf schließt einen PR mit roter CI selbst** (Otto, 27.11.2026). `Close-EarlierRuns` ersetzt `Close-FailedRuns`: Von den offenen PRs **des angemeldeten Benutzers** (`--author @me`), im Repo (nicht aus einem Fork), mit Titel „Harvest run …“ und Branch `harvest/<Tag>[-…]` schließt er (1) wie bisher Drafts mit Titel „… (failed)“ und (2) jeden PR, bei dem ein Pflicht-Check **fehlgeschlagen** ist (Bucket `fail`; ein abgebrochener oder übersprungener Check zählt nicht, ein Re-Run kann ihn noch grün machen), mit dem Kommentar „Geschlossen vom naechsten Harvest-Lauf. Pflicht-Check rot: <Namen>. Ein neuer Lauf macht die Dateien aus dem aktuellen main neu; … Der Branch wird geloescht.“ und `--delete-branch`, danach löscht er den lokalen Branch. Auch Commits, die Otto von Hand auf dem Branch nachgelegt hat, schützen ihn nicht (bei rotem Check wird er geschlossen; auf GitHub lässt sich der Branch wiederherstellen). Ein PR, dessen Checks noch laufen, oder ein grüner, der nicht gemergt wurde (Merge abgelehnt, Zeitlimit), bleibt und steht in der Befundliste (A10). Nichts davon hält den Lauf an; die Zeile im Fenster nennt die Nummern.
   - **Beobachtung aus §22a.6 behoben:** `gh pr checks --json` beendet sich laut Hilfe mit 8 bei wartenden Checks (bei roten vermutlich mit 1, nicht geprüft); `Lines` gab bei jedem Exit-Code ≠ 0 `$null` zurück, `Get-CheckState` las das als „wartet“, und ein roter Check hätte das Skript 90 Minuten warten lassen. `Lines` nimmt jetzt eine Liste erlaubter Exit-Codes (`@(0, 1, 8)` nur für diesen Aufruf); entscheidend ist die Liste der Checks, nicht der Exit-Code. Ohne Liste (noch keine Checks) gilt „wartet“. `Get-CheckState` merkt sich die Namen der roten Checks (`$script:RedChecks`) für den Kommentar.
   - **Nicht geprüft in der Sitzung:** das Skript (keine PowerShell) und das Verhalten von `gh` (ob `--json` bei rotem Check mit 1 oder 0 endet: beides wird gelesen). Die Tests halten den Text fest (ASCII, nur eigene PRs, Titel und Branch, nur Zustand `fail`, Kommentar mit Grund, `--delete-branch`, Zeile im Fenster für Ernte und Bericht).
6. **Vor dem nächsten Doppelklick** (Otto): diesen PR mergen; sonst läuft der nächste Lauf mit dem alten Test und dem alten Skript (ein zweiter Lauf am selben Tag scheitert wieder, #425 bleibt offen). Danach nichts: kein Branch löschen, kein PR schließen, kein `git pull`. Die Images baut das Skript selbst (`compose up --build`).

**F20 — Warum stoppte die Ernte von govdata am 25.11. um 15:43 mit `robots` (§22b.3)?** Die Meldung nennt nur den Host, nicht den verweigerten Pfad.
1. Otto schickt die Zeilen von `..\earthx-ausgaben\2026-11-25_1543\harvest-govdata.txt` (ohne Adressen mit Schlüsseln), danach prüfe ich es **(Empfehlung)**
2. Ich ergänze vorab den Pfad in der Meldung des Gateways (`RobotsDisallowed`) und im Bericht der Ernte, dann steht er beim nächsten Fehlschlag im Befund; das ändert `gateway` (Sicherheitsmodul, eigene Aufgabe, Stufe B)
3. Nichts tun; der nächste Lauf zeigt, ob es wieder auftritt

**Antwort Otto (27.11.2026): F20 = 3.** Nichts tun; der nächste Lauf zeigt, ob der `robots`-Stopp wieder auftritt. Tritt er auf, schickt Otto die Zeilen aus `harvest-govdata.txt`, und die Ursache wird dann geprüft. Keine Änderung an `gateway` oder Ernte.

## 23. Fix 3: Linkprüfung nach dem ersten Probelauf schärfen (25.11.2026, Stufe B)

Grundlage: Probelauf vom 25.11. (`docs/harvest/laeufe/2026-11-25/`, PR [#419](https://github.com/oscipal/earthX/pull/419)): fällig 102 662, geprüft 95 821, bestanden 11 406, durchgefallen 15 467, nicht prüfbar 68 948. Aus der Sitzung wird keine Quelle abgerufen (`adr/0002`); die Formen der Schnittstellen stammen aus Dokumentation und Quellcode der Portal-Software (Belege je Zeile in `linkcheck.yaml`). Zwei Draft-PRs: PR A Linkprüfung und Befundliste (Punkte 1–4, 6, dieser Nachtrag), PR B `not_a_licence` (Punkt 5).

### 23.1 GovData-Adressform (Punkt 1)

- **Bestätigt (Otto, 25.11.2026):** `https://www.govdata.de/suche/daten/<name>` führt zur Seite des Datensatzes (Beispiel `3d-meshes-brandenburg`), `/web/guest/suchen/-/details/<name>` und `/daten/-/details/<name>` nicht. `catalog_page` hatte schon diese Form; neu `catalog_page_check.form_confirmed_on: 2026-11-25`. Ab dem nächsten Lauf werden die rund 56 500 Katalogseiten über `package_search` geprüft (eine Anfrage je 40 Namen).
- **Geht es über die Extraktor-Version von selbst? Nein.** `catalog_page` ändert sich nicht, also auch die Version nicht. Die Links in alter Form baut nicht `catalog_page`: Sie stehen in den Daten (Feld `url`, `extras` `uri`/`guid`) und sind Rang-2-Kandidaten [P, `ckan.py` `_page_candidates`]. **Neu:** Einstellung `catalog_page_aliases` der Quell-Datei (nur CKAN, mit `{name}`): Eine Adresse in einer dieser Formen ist nie Link „Source“, der Fund bekommt seine Katalogseite in der Form von `catalog_page`. Die Liste geht in die Extraktor-Version ein; mit dem geänderten `ckan.py` wertet der nächste Harvest jeden Fund ohne Anfrage neu aus.
- **A25** Eine Adresse in alter Form fällt als Kandidat weg, statt umgeschrieben zu werden: Nennt sie den eigenen Namen, ist das Ergebnis dasselbe; nennt sie einen anderen, ist die eigene Katalogseite richtig.
- Offen beobachtet, nicht geändert: `robots_exception.evidence` nennt noch `https://www.govdata.de/daten/-/details/govdata-metadatenkatalog` (Ottos Beleg vom 19.11.); die Form führt heute nicht mehr zur Seite. Neuer Beleg nur von Otto.

### 23.2 Seiten, die per Skript laden: Prüfung je Linkform (Punkt 2)

`no_title` traf 12 553 Links, fast alle aus Single-Page-Apps. Grundsatz bleibt: **„Seite antwortet“ ist nie bestanden.** Neu ist die Liste `link_forms` in `backend/catalog/linkcheck.yaml`, eingestellt je Form wie `catalog_page_check`, ohne Sondercode je Host:

```yaml
link_forms:
  - link: https://www.geoportal.rlp.de/map?LAYER[id]={layer}&LAYER[zoom]={zoom}
    check: api            # oder none (mit why)
    api: https://www.geoportal.rlp.de/mapbender/php/mod_layerISOMetadata.php?SERVICE=WMS&outputFormat=iso19139&Id={layer}
    evidence: https://github.com/mrmap-community/Mapbender2.8/blob/master/http/php/mod_layerISOMetadata.php
    form_confirmed_on: null
```

- **Form:** Host, Teile des Pfads und des Fragments, Namen der Abfrage (Reihenfolge egal, keiner zu viel oder doppelt) wie in `link`; ein Platzhalter nimmt einen ganzen Teil aus `[A-Za-z0-9._~-]`, so dass kein Wert die Adresse der Schnittstelle verlassen kann.
- **`check: api`:** Gefragt wird nur die Schnittstelle (über `gateway`, Allowlist genau ihre Hosts, Takt und `robots.txt`), nie die App. Bestanden wie eine Seite: `200`, und der Datensatz nennt Titel oder Kennung des Eintrags. Unbekannte Kennung: `404` (fällt durch, §23.3) oder ein Datensatz ohne diesen Titel (`no_title`). Erst mit `form_confirmed_on`, sonst `form_unconfirmed`.
- **`check: none`:** keine belegte sichere Prüfung; `no_safe_check`, Einträge unsichtbar, Befund `UNGEPRUEFT <Form>` mit Zahl.

| Form (Links im Lauf) | Prüfung | Beleg |
|---|---|---|
| `www.geoportal.rlp.de/map?LAYER[id]…` (6 727) und `www.geoportal.hessen.de/…` (36) | `api`: ISO 19139 des Layers aus Mapbender 2; antwortet auch bei unbekannter ID mit `200` und „title not given“, also entscheidet nur der Titel | Quellcode Mapbender 2.8 (Fork mrmap-community); Pfad bei Hessen nur aus der gemeinsamen Software [A] |
| `open.bydata.de/datasets/{id}` (2 901) | `api`: piveau hub-search `GET /datasets/{id}`, `404` bei unbekannter ID | OpenAPI und README von piveau-hub-search; Basispfad `/api/hub/search` ist der Standard der Software, bei bydata nicht belegt [A] |
| GeoNetwork `…/srv/{lang}/catalog.search#/metadata/{uuid}` (Herne 130, Frankfurt 126, geocat.ch 59) | `api`: `…/srv/api/records/{uuid}/formatters/xml`, `404` bei unbekannter UUID | Quellcode GeoNetwork 3.12 und 4 (`MetadataApi`, `ApiUtils`) |
| `odlinfo.bfs.de/…/Messstelle.html?id={kenn}` (301) | `api`: WFS des BfS, Zeitreihe 24 h mit `viewparams=kenn:{kenn}`; unbekannte Kennung vermutlich leere Antwort mit `200`, dann `no_title` | OpenAPI bundesAPI/strahlenschutz-api, Datenschnittstelle ODL-Info |
| `mobilithek.info//offers/{id}` (803) | `none` | keine Schnittstelle je Angebot dokumentiert |
| `map.bern.ch/geoportal/#/produkt/{x}` (133), `data.geo.so.ch?filter=` (154), `www.agi.dij.be.ch/…detail.html?type=geoproduct&code=` (211), `metadata.geo.sg.ch/produkte/{x}` (47), `www.kiel.de/opendata/index.php?id=` (64) | `none` | keine Schnittstelle je Produkt dokumentiert |
| `datenregister.berlin.de/dataset/{id}` (402, alle `403`) | `none` | §23.4 |

**Wichtig für den nächsten Lauf:** Er ist kein Probelauf mehr (`docs/harvest/laeufe/` hat einen Ordner). Bisher hielt der Schutz die veröffentlichten Einträge dieser Formen sichtbar; jetzt sind sie `form_unconfirmed` bzw. `no_safe_check`, also ungeprüft, und werden verborgen (nicht gelöscht), bis eine Prüfung besteht. Mit Ottos Bestätigung (F15) kommen die `api`-Formen im übernächsten Lauf zurück.

### 23.3 Tote Links nicht schützen (Punkt 3)

`open.rlp.de/dataset/{x}` (1 268× `404`) und `registry.gdi-de.org/id/de.bw/{id}` (1 043× `404`) waren vom Schutz gedeckt. Neu: `404` und `410` zählen für den Schutz nicht und werden nie geschützt, auch wenn ihre Gruppe geschützt ist; solche Einträge werden auch in großer Zahl verborgen. Der Schutz bleibt für Timeouts, `429`, `5xx`, `no_title`, `403` und die übrigen Gründe. Die Laufdateien zeigen sie als „weg (404/410)“.

- **A26** `404`/`410` zählen weder im Zähler noch im Nenner des Anteils: Ein Host mit 100 toten und 20 `no_title` bleibt geschützt (20 von 20), statt dass die `no_title` mit verborgen würden.
- **Grenze:** Ein falsch gebautes Muster, dessen Adressen alle `404` liefern, wird jetzt ganz verborgen. Dagegen hilft nur, dass Adressformen bestätigt sind (`catalog_page_check`, `link_forms`).

### 23.4 `403` bei datenregister.berlin.de (Punkt 4)

Nicht der User-Agent: Das Berliner Open-Data-Handbuch nennt das Datenregister das „nicht-öffentliche“ Redaktionssystem des Portals (Konto nötig); öffentlich ist `daten.berlin.de` [Q: github.com/berlinonline/open-data-handbuch]. Am `gateway` ändert sich deshalb nichts; die Form steht als `none` in `linkcheck.yaml`. Ob die Links auf die öffentliche Seite umgebaut werden können, ist F17.

### 23.5 Keine Lizenz (Punkt 5, PR B)

Nach Ottos Regel (19.11.2026, Lizenzliste §1 K7 und §3) sind Feed-Adressen, Seiten-URLs, Zugangsangaben, INSPIRE `noLimitations`, Haftungsausschlüsse und Hinweise wie „Weitere Informationen … über das Portal“ nie Lizenzen. Neue Datei `backend/catalog/licenses/not_a_licence.yaml` (je Zeile `statement`, `kind`, `match` `exact` oder `prefix`, `added_on`); der Lader prüft, dass keine Angabe zugleich in `terms.yaml` oder `spellings.yaml` steht. Wirkung: Eine solche Angabe zählt beim Abgleich nicht. Hat ein Fund nur solche Angaben, wartet er still als `no_licence` und steht nicht mehr als „wartet auf Einstufung“ in der Befundliste; die Liste der wartenden Angaben (`spellings`) lässt sie weg.

Vorschlag aus dem Lauf (Otto bestätigt im PR, F19):

| Funde | Angabe | Art |
|---|---|---|
| 332 / 19 | „Weitere Informationen zu den Daten und Veröffentlichungen erhalten Sie über das Portal“ (mit und ohne Punkt) | Hinweis |
| 166 | `https://data-lra-cha.opendata.arcgis.com/api/feed/dcat-ap/3.0.0.json` | Feed |
| 116 | `https://www.offenedaten-wuppertal.de/page/nutzungsbedingungen-kontakt-lizenzen` | Seite |
| 82 / 5 | „Es gelten keine Zugriffsbeschränkungen“ (mit und ohne Punkt) | Zugang |
| 36 | `http://inspire.ec.europa.eu/metadata-codelist/LimitationsOnPublicAccess/noLimitations` | Zugang |
| 18 | `https://opendata.kreis-borken.de/pages/datenschutz` | Seite |
| 16 / 5 | „Der Zugang zu den Daten ist nach § 3 (§ 6) des Informationsfreiheitsgesetzes beschränkt.“ | Zugang |
| 8 | „Es erfolgt ein kompletter Haftungsausschluss. …“ (Präfix, der volle Text liegt der Sitzung nicht vor) | Haftungsausschluss |

Nicht aufgenommen: `mdd-nrw-nutzungsbedingungen` (27): der Name von Nutzungsbedingungen, laut Lizenzliste „Otto: Bedingungen lesen“; also eine mögliche Lizenz.

### 23.6 Befundliste kürzer (Punkt 6)

Je Host ein Befund `SCHUTZ <Host>` mit den Zahlen des Hosts und den geschützten Mustern als Unterpunkte (die fünf größten mit Zahl, dann „und n weitere Muster, siehe `linkpruefung.md`“); Beispiele stehen nur noch in `linkpruefung.md`. Ein Muster ohne geschützten Host steht unter seinem Host mit „Host nicht geschützt“. `befunde.md` ist einmalig von Hand umgestellt (100 Zeilen → 27 Befunde), damit der nächste Lauf nicht die alten Schlüssel als erledigt abhakt.

- **A27** `MUSTER`-Befunde nur noch bei mindestens 5 Fehlschlägen (durchgefallen samt `404`/`410`); ungeprüfte Formen stehen als `UNGEPRUEFT`, nicht zusätzlich als `MUSTER`. Ein Muster, das nur an `robots.txt` scheitert, steht damit nur in `linkpruefung.md`.

### 23.7 Fragen an Otto

**F15 — Adressformen der `api`-Prüfung bestätigen?** Je Form einen Link im Browser öffnen (aus `linkpruefung.md` des Laufs vom 25.11., z. B. RLP `…/map?LAYER%5Bzoom%5D=1&LAYER%5Bid%5D=42853`, bydata `…/datasets/zaehlstellen-b512-2012`) und prüfen, ob die Seite den Datensatz zeigt.
1. Du nennst im PR die Formen, die stimmen; ich setze `form_confirmed_on` auf den Tag deines Tests, vor dem nächsten Lauf **(Empfehlung)**
2. Alle sieben ohne Test bestätigen
3. Bleiben unbestätigt (Einträge unsichtbar)

**F16 — bydata: Basispfad der Schnittstelle nicht belegt** (`/api/hub/search` ist der Standard von piveau).
1. Du öffnest zusätzlich `https://open.bydata.de/api/hub/search/datasets/zaehlstellen-b512-2012`; zeigt er JSON mit dem Titel, bleibt die Form `api` **(Empfehlung)**
2. Form auf `none` setzen

**F17 — Berlin?**
1. Bleibt `none` (ungeprüft, unsichtbar), Befund `UNGEPRUEFT` **(Empfehlung)**
2. Eigene Aufgabe: Links auf `https://daten.berlin.de/datensaetze/<name>` umbauen (ob der Name dem CKAN-Namen entspricht, ist nicht belegt; braucht deinen Browsertest)

**F18 — Fund mit echter Lizenz und einer Nicht-Lizenz-Angabe daneben?**
1. Die Nicht-Lizenz zählt nicht, die eingestufte Lizenz entscheidet (wie gebaut) **(Empfehlung)**
2. Der Fund wartet weiter (`unknown_licence`)

**F19 — Liste `not_a_licence` (§23.5)?**
1. So übernehmen, `mdd-nrw-nutzungsbedingungen` bleibt draußen, Haftungsausschluss als Präfix **(Empfehlung)**
2. Auch `mdd-nrw-nutzungsbedingungen` aufnehmen
3. Haftungsausschluss erst mit vollem Text (dann wartet er weiter in der Liste)

### 23.8 Antworten Otto (25.11.2026) und Nachtrag

- **F15 = 1:** Ottos Browsertest vom 25.11.: Alle sieben `api`-Formen zeigen den Datensatz (RLP, Hessen, bydata, Herne, Frankfurt, geocat.ch, BfS); `form_confirmed_on: 2026-11-25` für alle.
- **F16 = 1:** `https://open.bydata.de/api/hub/search/datasets/zaehlstellen-b512-2012` zeigt den Datensatz; bydata bleibt `api`.
- **F17 = 1:** Berlin bleibt `none`; Befund H-2026-11-25-01 in `befunde.md`: Links auf `daten.berlin.de` umstellen (eigene Aufgabe).
- **F18 = 1, F19 = 1:** PR B wie vorgeschlagen.
- **A28 (Nachtrag beim Umsetzen):** Ein geschütztes Ergebnis ist im nächsten Lauf wieder fällig (Priorität 2 wie `unchecked`), nicht erst nach 30 Tagen. Vorher galten durchgefallene, geschützte Ergebnisse des Probelaufs als frisch: Die Regeln dieses Nachtrags (404 ohne Schutz, Prüfung je Linkform) hätten für RLP, bydata, `open.rlp.de` usw. erst nach einem Monat gegriffen, und die Einträge wären so lange sichtbar geblieben. Ein Schutz entscheidet nichts; also wird erneut geprüft. Kosten: Hosts, die dauerhaft geschützt bleiben (z. B. `www.gkd.bayern.de` mit rund 7 800 Links bei 1 s, etwa 2,2 h), werden in jedem Lauf geprüft und teilen sich das Budget mit dem Rest; die Hosts laufen parallel.
- **Schätzung des nächsten (ersten echten) Laufs [A]:** Der Probelauf hätte 9 213 veröffentlichte Einträge verborgen. Dazu kommen, weil der Schutz sie nicht mehr hält: rund 2 300 tote Links (`open.rlp.de` 1 268, `registry.gdi-de.org/id/de.bw` 1 043) und rund 1 800 Links der Formen ohne sichere Prüfung (Mobilithek 803, Berlin 402, Kanton Bern 211, Solothurn 154, Stadt Bern 133, Kiel 64, St. Gallen 47). Zusammen **etwa 13 000** von rund 102 000 sichtbaren Einträgen (Spanne grob 11 000–16 000). Unsicher: die rund 10 300 Links der `api`-Formen (bestehen sie, bleiben sie sichtbar; fällt bei einer Form ein großer Anteil durch, greift wieder der Schutz) und die 56 500 GovData-Katalogseiten über die CKAN-API (erwartet fast alle bestanden). Die Zahlen der Gruppen zählen Links aller Zustände, nicht nur veröffentlichte; die Schätzung ist deshalb eher eine Obergrenze. Die Laufdateien nennen nach dem Lauf die genaue Zahl.

## 24. QS-4 Teil B: Ein ruhender Host beendet den Lauf als Pause (19.12.2026, Stufe A)

Auftrag QS-4 von Otto (Text, ohne eigene Plan-Datei), Teil B. Teil A (Takt je Adresse) steht in `docs/plans/querschnitt/takt-je-adresse.md` §13.

### 24.1 Befund

Protokoll des Harvest-Laufs vom 19.12.2026:

```text
bev-atom: Lauf 119 (voll) interrupted (der Host ruht (Unterbrecher oder Platz zu weit weg))
Ernte bev-atom gescheitert: Der Harvest endete mit Fehler (Exit-Code 1). Grund: Stand der Quelle: gültig 0 (davon Ausdehnung unbekannt 0), ungültig 672 (ohne gültigen Link 672)
bev-atom: 0 Herausgeber in der Datenbank, 0 Zeilen (0 neu oder geändert), je 32 Lizenzen; Funde ohne Herausgeber: 0
```

### 24.2 Ursache, belegt aus dem Code

1. **Exit-Code 1 kam aus A24 (§22 Punkt 2).** `host_resting` zählte dort ausdrücklich als Fehler, nicht als Pause. `harvest.main` gab für jedes `interrupted` außerhalb von `PAUSE_REASONS` den Exit-Code 1 zurück. Das Skript schrieb die Quelle in `quellen-fehler.txt` und meldete „Ernte … gescheitert“.
2. **„Grund“ ist nicht die Ursache.** Das Skript nimmt als Grund die letzte Zeile der Ausgabe, die ein Signalwort trägt (`Reason`, `reason()` in `deploy/harvest-cycle.sh`): erst „failed“, dann „error … invalid …“. Die Ursache stand in der Zeile davor (`interrupted (der Host ruht …)`). „ungültig 672“ traf das Signalwort `invalid` nicht (deutsch), es war einfach die letzte Zeile.
3. **„Stand der Quelle“ zählt den ganzen Bestand, nicht diesen Lauf.** `source_summary` (`catalog/harvest_store.py:378`) zählt alle Zeilen von `earthx_record_state` der Quelle, nach Zustand und Grund, ohne Bezug auf den Lauf. `run_harvest` ruft es nach **jedem** Lauf auf (`discovery/harvest.py:713`), auch nach einem unterbrochenen. Danach schreibt `finish_run` diese Summe als `invalid` in die Zeile des Laufs (`run.counts.invalid = sum(summary.invalid.values())`). Die Zahl in der Zeile eines Laufs ist also ebenfalls der Bestand.
4. **Der unterbrochene Lauf hat keinen Fund bewertet.** `HostResting` endet in `run_harvest` als `interrupted`/`host_resting` (Zeile 676 f.). Danach passiert:
   - Kein Fund ist gelesen. Der Unterbrecher greift vor der ersten Antwort des Feeds; `_Fetcher` gibt `HostResting` ohne 429 und ohne Fehlerserie weiter (Zeile 337 ff.).
   - Nichts wird `gone`. `mark_gone` läuft nur nach einer vollständig gelesenen Liste (`listing.complete`, Zeile 517 ff.), und dahin kommt der Lauf nicht.
   - `_settle` läuft und leitet nur Funde neu ab, deren Extraktor veraltet ist oder deren Link nicht mehr zu den Sammelseiten passt (Zeile 583 ff.). Es liest dafür nur die gespeicherten Rohantworten und schickt keine Anfrage. Ein unveränderter Extraktor ergibt dieselben Zustände.

   **Antwort auf die Frage von Otto:** Die 672 stammen aus früheren Läufen. Der unterbrochene Lauf hat keinen Fund als „ohne gültigen Link“ gezählt, den er nicht besucht hat. Er hat überhaupt keinen Fund neu bewertet. Er hat nur den Bestand ausgegeben. Belegt ist das zusätzlich durch die Laufdateien seit dem 01.12.: bev-atom steht in jedem Lauf mit „Funde 0“.
5. **Kein Eintrag verborgen oder zurückgestuft.** Bei Exit-Code 1 lässt das Skript den Bericht der Quelle aus. Damit gibt es in diesem Lauf kein `settle_missing` und keinen neuen Stapel. Die Zeile von `grants` nennt 0 Herausgeber und 0 Zeilen. bev-atom hat ohnehin keinen gültigen Fund, also keinen Eintrag in `earthx_listed_entry`, der verborgen werden könnte; ein Stapel braucht mindestens einen Eintrag (`entries > 0`, Migration 032). Der Block in §24.5 zeigt es aus der Datenbank.
6. **Lücke, die bleibt:** Das Skript ließ den Bericht zwar aus, aber nur, weil es den Lauf als Fehler ansah. Eine Einordnung als Pause mit Exit-Code 75 hätte den Bericht laufen lassen (A24: „0 und 75 sind Erfolg, der Bericht der Quelle läuft weiter“). Der Bericht hätte dann einen neuen Stapel gebildet und `settle_missing` über einen Bestand ausgeführt, den der Lauf nicht gelesen hat. Bei bev-atom ohne Einträge folgenlos, bei einer Quelle mit Einträgen nicht. Deshalb bekommt der ruhende Host einen eigenen Code statt 75.

### 24.3 Lösung ([#588](https://github.com/oscipal/earthX/pull/588))

Nach Ottos Sollverhalten (QS-4): Ein Lauf, den der Unterbrecher oder ein ruhender Host stoppt, ist eine planmäßige Pause. Er ändert keinen Zustand eines Eintrags und keinen Stapel, und der nächste Lauf setzt fort.

- `harvest.main`: `interrupted` mit `host_resting` gibt den neuen Exit-Code **77** zurück (`EXIT_RESTING`). Der Code ist verschieden von 75 (`EXIT_PAUSED`) und 76 (`EXIT_STOPPED`). Der Text der Zeile endet mit „der nächste Lauf setzt fort“.
- `scripts/harvest-cycle.ps1` und `deploy/harvest-cycle.sh`: 77 ist kein Fehler. Die Quelle kommt in `quellen-pause.txt` mit dem Hinweis „Der Host von <quelle> ruht, der naechste Lauf setzt fort; kein Bericht in diesem Lauf“. Der Bericht der Quelle wird übersprungen: kein `settle_missing`, kein neuer Stapel, kein `grants` aus diesem Stand.
- Zustände der Funde: unverändert (siehe 24.2 Punkt 4). Ein Lauf eines vollen Durchgangs behält wie bei jeder Unterbrechung seinen Platz; bev-atom (Atom-Feed, ein Abruf) liest im nächsten Lauf den Feed neu.
- **Abweichung von A24:** `host_resting` war dort Fehler. Diese Einordnung ersetzt die Anweisung von Otto (QS-4). Für `robots`, `upstream`, `lease_expired` und `shape` bleibt A24, wie es ist.
- **Tests:**
  - `test_harvest_cli.py`: 77 für `host_resting`, 1 für `failed`/`host_resting`, 77 verschieden von 75 und 76.
  - `test_harvest_cycle_script.py`: PowerShell, Pause ohne Bericht.
  - `test_deploy_harvest.py`: Shell, 77 wie 75 kein Fehler, aber ohne Bericht.
  - `integration/test_harvest_command.py`: Ein voller Lauf, danach ein Lauf mit ruhendem Host. Er sendet 0 Anfragen, setzt nichts auf `gone`, lässt alle Zustände und die Summe der Quelle gleich.

### 24.4 Frage F22 (beantwortet)

**F22 — Die 672 ungültigen Funde von bev-atom („ohne gültigen Link“).** Aus dem Code, nicht geprüft an der Datenbank: `atom.py` legt Einträge mit derselben Kennung zu einem Fund zusammen. Ein Fund ist `no_link`, wenn kein Eintrag einen HTML-Link (`describedby`/`alternate`) trägt und es keine Katalogseite gibt. Die Katalogseite entsteht nur aus einer Kennung, die `_CODE` erfüllt. Eine Kennung als URI (mit `/`) erfüllt `_CODE` nicht; ihr Fund bekommt einen Schlüssel `c-…` und keine Katalogseite. Ein Eintrag ohne Kennung bekommt `t-…` (Titel). 672 Funde ohne Link sprechen für eines von beiden. Der Block in §24.5 zählt die Schlüsselformen.
1. Nach dem Block eine eigene Aufgabe für bev-atom (Kennung als URI lesen oder Link aus dem Feed), Stufe B **(Empfehlung)**
2. Bleibt, wie es ist; bev-atom liefert weiter 0 Funde
3. bev-atom abschalten, bis die Ursache klar ist

**F22 = 1 (Otto, 19.12.2026):** eigene Aufgabe für bev-atom nach Ottos Prüflauf `bev-atom-stand` (§24.5). In diesem PR nur vermerkt, kein Code.

### 24.5 Prüfblock für Otto

Liest nur die lokale Datenbank, ruft keine Quelle ab. Er zeigt:
- die letzten Läufe von bev-atom (ohne Nummern);
- den Bestand nach Zustand, Grund und Form des Schlüssels, mit dem Tag, an dem ein Fund zuletzt gesehen wurde;
- die Zustandswechsel seit dem 01.12.;
- die Einträge und Stapel der Quelle;
- den Unterbrecher von `data.bev.gv.at`: `paused_at` gesetzt heißt Unterbrecher, sonst war der Platz zu weit weg.

Aufruf:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 588 -Name bev-atom-stand
```

Erwartung:
- Der Lauf vom 19.12. steht als `interrupted`/`host_resting` mit 0 Anfragen.
- In `zustand.csv` sind alle 672 ungültig mit `no_link`, zuletzt gesehen vor dem 19.12.
- In `wechsel.csv` gibt es keinen Wechsel am 19.12.
- `eintraege.csv` und `stapel.csv` sind leer.

<!-- local-check:bev-atom-stand -->
```powershell
$queries = [ordered]@{
    'laeufe'    = "SELECT to_char(started_at, 'YYYY-MM-DD HH24:MI') AS start, kind, status, coalesce(stop_reason, '') AS stop_reason, requests, found_new, found_changed, found_unchanged, invalid, gone FROM public.earthx_harvest_run WHERE source_id = 'bev-atom' ORDER BY started_at DESC LIMIT 15"
    'zustand'   = "SELECT s.state, coalesce(s.reason, '') AS reason, CASE WHEN s.source_key LIKE 'c-%' THEN 'kennung-uri' WHEN s.source_key LIKE 't-%' THEN 'titel' ELSE 'kennung' END AS schluessel, r.started_at::date AS zuletzt_gesehen, count(*) AS funde, count(DISTINCT s.extractor_version) AS versionen, max(s.updated_at)::date AS zuletzt_geaendert FROM public.earthx_record_state s JOIN public.earthx_harvest_run r ON r.run_id = s.last_seen_run WHERE s.source_id = 'bev-atom' GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3, 4"
    'wechsel'   = "SELECT at::date AS tag, coalesce(from_state, '') AS von, to_state AS nach, coalesce(reason, '') AS reason, count(*) AS funde FROM public.earthx_state_transition WHERE source_id = 'bev-atom' AND at >= date '2026-12-01' GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3, 4"
    'eintraege' = "SELECT state, count(*) AS eintraege FROM public.earthx_listed_entry WHERE source_id = 'bev-atom' GROUP BY 1 ORDER BY 1"
    'stapel'    = "SELECT created_at::date AS tag, state, entries FROM public.earthx_listing_batch WHERE source_id = 'bev-atom' ORDER BY created_at DESC LIMIT 10"
    'host'      = "SELECT host, failures, pauses, to_char(paused_at, 'YYYY-MM-DD HH24:MI') AS paused_at, to_char(paused_until, 'YYYY-MM-DD HH24:MI') AS paused_until, to_char(updated_at, 'YYYY-MM-DD HH24:MI') AS updated_at FROM public.earthx_source_host WHERE host = 'data.bev.gv.at'"
}

foreach ($name in $queries.Keys) {
    $sql = "COPY (" + $queries[$name] + ") TO STDOUT WITH (FORMAT csv, HEADER, DELIMITER ';');`n"
    $lines = $sql | docker compose exec -T postgres sh -c 'psql -X -q -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB'
    if ($LASTEXITCODE -ne 0) { throw "psql scheiterte bei $name (Exit $LASTEXITCODE)" }
    $lines | Set-Content -Encoding UTF8 (Join-Path $out "$name.csv")
    Write-Host ('{0,-10} {1} Zeilen' -f $name, [math]::Max(0, @($lines).Count - 1))
    $lines | ForEach-Object { Write-Host "  $_" }
}
Write-Host "Fertig: $out"
```
<!-- /local-check -->

### 24.6 Prüfung der Skripte gegen Windows PowerShell 5.1 (19.12.2026)

PowerShell lief in der Sitzung nicht. Ich habe die Behandlung von 77 Zeile für Zeile gelesen. Stand der Zeilen: dieser Branch mit QS-4 Teil A (#587) aus `main`.

**Stellen, die 77 erzeugen oder auswerten:**
- `backend/earthx/discovery/harvest.py`:
  - Z. 778 `EXIT_RESTING = 77`.
  - Z. 1081 f.: `main` gibt 77 zurück, wenn ein Lauf `interrupted` mit `host_resting` endet. Diese Prüfung steht vor der auf `PAUSE_REASONS`; `failed` mit `host_resting` bleibt 1.
- `scripts/harvest-cycle.ps1`:
  - Z. 60 `$RestingCode = 77`.
  - Z. 399–404, Ernten: `$Resting += $source`, Zeile in `quellen-pause.txt`, Hinweis.
  - Z. 426–429, Bericht übersprungen.
  - Indirekt: Z. 418 f. und 465 (Register und Kandidaten lesen nur `$Harvested`, eine ruhende Quelle steht nicht darin).
- `deploy/harvest-cycle.sh`:
  - Z. 55 `RESTING_CODE=77`.
  - Z. 666–670, Ernten.
  - Z. 705–708, Bericht übersprungen.
  - Indirekt: Z. 684–692 und 746 f. (`harvested`).
- `backend/earthx/discovery/cycle.py` `_pauses` liest den Code nicht, sondern `quellen-pause.txt`. Das README zeigt „Hinweis, planmäßige Pause (kein Fehler)“ mit der Zeile `<quelle>: Lauf … interrupted (der Host ruht …; der nächste Lauf setzt fort)`.
- `discovery/schedule.py` (`harvest-tick`) startet keinen Harvest und sieht 77 nie.

**PowerShell 5.1, geprüft:**
1. **`$LASTEXITCODE`:**
   - `Native` (Z. 88 ff.) liest `$LASTEXITCODE` direkt nach `& $exe @rest 2>&1 | ForEach-Object { Text-Of $_ }`. Nur native Programme setzen den Wert; `ForEach-Object` und `Text-Of` ändern ihn nicht.
   - `docker compose run --rm` gibt den Exit-Code des Containers weiter, also 77.
   - Die Funktion gibt nur `$code` aus. `AppendAllText`, `WriteAllLines` und die Zuweisungen schreiben nichts in die Pipeline. `$code` ist also eine Zahl, kein Array, und `-eq` vergleicht sie, statt zu filtern.
   - 75 nimmt seit Fix 1 (§22) denselben Weg und wurde in Ottos Läufen so ausgewertet.
2. **`$ErrorActionPreference`:**
   - Global gilt `Stop` (Z. 40). `Native` setzt um den Aufruf `Continue` und stellt den alten Wert im `finally` zurück. stderr von `docker` wird damit zu Text und bricht nicht ab.
   - Der Zweig für 77 ruft nur `[System.IO.File]::AppendAllText`, `Join-Path` und `Say` auf, die unter `Stop` nichts werfen.
   - Kein `throw` im Zweig, also kein Abbruch des Laufs.
3. **Reihenfolge:**
   - `if ($code -eq 0)`, dann `elseif` 75, dann `elseif` 77, sonst Fehler. Die Fälle überschneiden sich nicht.
   - Im Bericht steht die Prüfung auf `$Resting` vor der auf `$Harvested`. Sonst hieße die Meldung „Ernte gescheitert“.
   - 76 (gestoppt) behandelt nur `deploy/harvest-cycle.sh`, in `step`, vor allen Zweigen. `harvest-cycle.ps1` kennt 76 nicht, weil der lokale Lauf keinen Stopp hat; 76 fiele dort wie bisher in den Fehlerzweig.
4. **Variablen:**
   - `$Harvested` und `$Resting` werden vor der Schleife als leere Arrays angelegt (Z. 386 f.). `+=` hängt Zeichenketten an; `-contains` vergleicht mit `$source` aus `Lines`, beides Zeichenketten.
   - Alles liegt im selben Gültigkeitsbereich (Rumpf des Skripts, kein Skriptblock).
   - Ein `Set-StrictMode` gibt es nicht. Die Variablen wären aber auch damit gesetzt.
5. **Syntax 5.1:**
   - Kein `??`, kein `?:` und kein `&&`. Die Texte sind ASCII („naechste“, „uebersprungen“); `test_harvest_cycle_script.py` prüft das.

**Bash, geprüft:**
- `"${resting[@]}"` mit leerem Array unter `set -u` ist ab Bash 4.4 erlaubt. Ein Ubuntu-Release der letzten Jahre bringt Bash 5 mit; die Version auf dem Server habe ich nicht geprüft.
- `printf '%s\n'` ohne Argumente gibt eine leere Zeile aus, die `grep -qxF -- "$source"` nicht trifft.

## 25. QS-5: bev-atom liefert keinen gültigen Fund (19.12.2026, Stufe B)

Auftrag QS-5 von Otto (Text, ohne eigene Plan-Datei), Draft-PR [#590](https://github.com/oscipal/earthX/pull/590). Teil 1: Ursache aus dem Code und Prüfblock `bev-atom-roh` (25.1–25.7).
Teil 2 nach Ottos Ausgabe und Antworten: Fix und Prüfblock `bev-atom-nach` (25.8–25.12).

### 25.1 Befund (Ottos Prüflauf `bev-atom-stand`, #588, 19.12.2026)

- Läufe 29.11. bis 17.12.: je 1 Anfrage, 672 Funde (29.11. neu, danach unverändert), ungültig 672, `gone` 0. Lauf vom
  18.12.: `interrupted`/`host_resting` (seit #588 Exit-Code 77, Pause).
- `earthx_record_state`: alle 672 `invalid` mit `no_link`, Schlüsselform „kennung-uri“ (`c-…`), eine
  `extractor_version`, zuletzt geändert am 06.12.
- Keine Einträge, keine Stapel, keine Zustandswechsel seit dem 01.12.

### 25.2 Warum ein Fund `no_link` wird (aus dem Code)

`discovery/atom.py`:

1. `feed_pages` liest den Dienst-Feed mit einer Anfrage. `_entry` macht aus jedem `atom:entry` eine flache Form: Titel,
   Zusammenfassung, `updated`, `rights`, Kennung (`inspire_dls:spatial_dataset_identifier_code`), Namensraum, Box aus
   `georss:polygon` und die Links mit `rel`, `type` und `href`. `id`, `author` und `category` des Eintrags fallen weg.
2. `group_entries` fasst Einträge mit derselben Kennung zu einem Fund zusammen (`_group_key`). Eine Kennung, die `_CODE`
   nicht erfüllt (erlaubt sind nur Buchstaben, Ziffern und `._:-`, also keine URI mit `/`), wird zu `c-` und einem
   Hash. Steht dieselbe Kennung in mehreren Namensräumen, hängt ein Hash des Namensraums an. `summarize` speichert je
   Fund den neuesten Eintrag ganz und von den anderen nur Titel, Stichtage, Boxen und Rechte. Das ist die Rohantwort in
   `earthx_raw_record`, nicht das XML.
3. `extract_dataset` braucht für einen gültigen Fund einen Link „Source“, also eine Seite für Menschen. Kandidaten sind:
   - Rang 2 (Datensatzseite): ein Link des neuesten Eintrags mit `rel` `describedby` oder `alternate` **und**
     `type` `text/html`;
   - Rang 3 (Katalogseite): `catalog_page` aus `bev-atom.yaml` mit `{id}` = Kennung, aber nur, wenn die Kennung
     `_CODE` erfüllt.
   Gibt es keinen davon, wirft der Extraktor `Invalid("no_link")`.
4. Einen Daten-Link sucht der Extraktor nicht. Links ohne `text/html` mit `rel` `alternate` (Dataset-Feeds) werden
   `distributions` mit Format `ATOM`, sie machen einen Fund aber nicht gültig.

Was der Extraktor für bev-atom als Link erwartet: einen HTML-Link im Eintrag oder eine Kennung als einfaches Token für
`https://data.bev.gv.at/geonetwork/srv/api/records/{id}`. Ein Schlüssel `c-…` heißt nach Punkt 2: Die Kennung ist keine
solche, also gibt es keine Katalogseite. Alle 672 Funde sind `no_link`, also trägt auch kein neuester Eintrag einen
Link mit `text/html`.

### 25.3 Was die Dokumente über den Feed sagen, und ein Widerspruch

- **M5-09 §2.4 und §2.5** (Ottos Messläufe vom 16.11.2026, Adapter `adapters/bev_atom.py`):
  - Jeder Eintrag hat `link` `alternate` (Dataset-Feed) und `describedby` (Metadaten).
  - Der Dataset-Feed hat genau einen Eintrag mit genau einem Link `image/tiff`, also die Datei.
  - Die Kennung ist der DOI der Kachel (`https://doi.org/10.48677/<uuid>`), alle 660, ohne Namensraum. M5-09 F6: „Jede
    Kachel hat einen eigenen DOI, die Serie keinen.“
- **M5-21 §8** (Ottos Mitschnitt vom 28.11.2026): Die Links sind `alternate` (`application/atom+xml`) und `describedby`
  (`application/xml`). Dort steht aber auch: „ein einziger Bezeichner für alle 672“, also ein Fund für den ganzen
  Dienst. Auf diesem Satz beruht die Erledigung von F7 und das Einschalten (F8), ebenso der Kopf von `bev-atom.yaml`.
- **Die Datenbank** zeigt 672 Funde. Nach `_group_key` gibt das 672 verschiedene Paare aus Kennung und Namensraum. Das
  passt zu M5-09 (eine Kennung je Eintrag), nicht zu M5-21 §8. Ungeprüft. Der Block zeigt es mit
  `eintraege_je_fund` und `kennungen_verschieden`.

### 25.4 Hypothesen

- **H1 (QS-4, F22): Die Kennung ist eine URI.** Gestützt durch den Code (25.2) und durch M5-09 (DOI mit `/`). Damit gibt
  es keine Katalogseite. Die Links sind nach M5-21 §8 kein `text/html`, also gibt es auch keine Datensatzseite. Das
  erklärt alle 672 `no_link`. Der Block bestätigt es oder verwirft es.
- **H2 (Planungs-Chat): zwei Feed-Ebenen, der Daten-Link steht erst im Dataset-Feed.** Die Struktur ist belegt (M5-09
  §2.4). Als Ursache verworfen:
  - Der Extraktor sucht keinen Daten-Link (25.2 Punkt 4).
  - Der Dataset-Feed trägt nur die Datei (`image/tiff`), keine Seite für Menschen. Ein Fund wäre auch mit der zweiten
    Ebene `no_link`.
  - Die zweite Ebene hieße 672 Folge-Anfragen je Lauf; die Quelle hat ein Budget von 5.

  Die Folge-Anfragen gibt es also nicht.
- **H3 (neu): Granularität.** Ist jeder Fund ein Eintrag (Kachel × Modell × Stichtag), wird auch ein behobener Link
  672 fast gleiche gelistete Einträge ergeben. M5-21 F7 = 1 sagt für diesen Fall: „bleibt `bev-atom` aus, bis eine
  Regel für Reihen da ist“. Der Link allein ist deshalb nicht der Fix. Siehe F24.

### 25.5 Prüfblock `bev-atom-roh`

Liest nur die lokale Datenbank, ruft keine Quelle ab. Der Block gibt ein Python-Skript über die Standardeingabe an
`python -` im Dienst `harvest` (`docker compose --profile harvest run --rm --no-deps -T`, wie `a14-bestand`). Das
Skript nutzt nur die Standardbibliothek und `psycopg`, liest über die Umgebungsvariablen `PG*` des Dienstes mit
`read_only` und entpackt `earthx_raw_record.raw_gzip` aller Funde von bev-atom.

Gespeichert ist die Zusammenfassung aus `summarize` (25.2 Punkt 2), nicht das XML. Deshalb zeigt der Block statt
„Elementen und Attributen“ die Pfade der gespeicherten Form mit Typ und Anzahl. Was `_entry` verwirft (`id`, `author`,
`category`, Link-Attribute außer `rel`, `type` und `href`), steht nicht in der Datenbank. Braucht der Fix das XML selbst,
fragt 25.7 nach einem Mitschnitt.

Ausgaben, alle ohne Titel, Texte und vollständige Adressen:

| Datei | Inhalt |
|---|---|
| `ueberblick.csv` | Funde nach Zustand und Grund; Einträge, Titel ohne Datum und Stichtage je Fund; Titelform des neuesten Eintrags (`kachel`, `serie`, `andere`, nach den Mustern aus `adapters/bev_atom.py`); Kennung vorhanden, passt zu `_CODE`, Zahl verschiedener Kennungen und Namensräume |
| `felder.csv` | jeder Pfad der gespeicherten Form mit Typ und Anzahl (Listen als `[]`) |
| `links.csv` | je Link des neuesten Eintrags: `rel`, `type`, Schema, Host, Pfadform, Anzahl |
| `kennungen.csv` | Form von Kennung und Namensraum: Schema, Host, Pfadform, passt zu `_CODE`, Anzahl |
| `bezug.csv` | je `rel` und `type`: ob die UUID der Kennung im Link wiederkehrt (`gleich`, `verschieden`, `keine uuid`) |
| `baum.txt` | Baum von zwei Beispielen (eine Kachel und eine Serie, sonst die ersten zwei): Pfad, Typ, Länge; Adressen nur als Form; `rel` und `type` mit Wert |

Pfadform: Eine UUID wird `{uuid}`, jede Ziffer `#`. Von der Query bleiben nur die Namen der Parameter. Eine Kennung, die
keine Adresse ist, zeigt nur ihre Form (Buchstabenfolgen `a`, Ziffern `#`).

Erwartung, wenn M5-09 stimmt:
- `eintraege_je_fund` 1 bei 672 Funden, `kennungen_verschieden` 672, `namensraum_vorhanden` nein.
- `kennungen.csv`: `code;https;doi.org;/##.#####/{uuid};nein;672`.
- `links.csv`: `alternate`/`application/atom+xml` und `describedby`/`application/xml`, kein `text/html`.
- `titelform_neuester`: `kachel` 660, `serie` 12.

Aufruf:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 590 -Name bev-atom-roh
```

<!-- local-check:bev-atom-roh -->
```powershell
$ErrorActionPreference = 'Stop'
$py = @'
import gzip
import json
import re
import sys
from collections import Counter

# The form a code must have for the catalogue page (backend/earthx/discovery/atom.py, _CODE).
CODE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,199}')
UUID = re.compile(r'[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}')
URL = re.compile(r'^(?P<scheme>[A-Za-z][A-Za-z0-9+.-]*)://(?P<host>[^/?#]*)(?P<path>[^?#]*)(?:\?(?P<query>[^#]*))?')
DAY = ' H\u00f6henraster 1m Stichtag [0-9]{2}[.][0-9]{2}[.][0-9]{4}$'
TILE = re.compile('^ALS (DTM|DSM) CRS3035RES50000mN[0-9]{7}E[0-9]{7}' + DAY)
SERIES = re.compile('^Serie ALS (DTM|DSM)' + DAY)


def path_form(text):
    return re.sub(r'[0-9]', '#', UUID.sub('{uuid}', text))


def form(value):
    """(scheme, host, path form) of an address; of anything else its shape: letters a, digits #, the rest kept."""
    if not isinstance(value, str):
        return ('-', '-', type(value).__name__)
    match = URL.match(value.strip())
    if match is None:
        return ('-', '-', re.sub(r'a+', 'a', re.sub(r'[A-Za-z]', 'a', path_form(value)))[:80])
    query = match['query']
    keys = '' if query is None else '?' + '&'.join(sorted({part.split('=', 1)[0] for part in query.split('&')}))
    return (match['scheme'].lower(), match['host'].lower(), (path_form(match['path']) + keys)[:200])


def title_class(title):
    if not isinstance(title, str):
        return 'ohne'
    if TILE.match(title):
        return 'kachel'
    if SERIES.match(title):
        return 'serie'
    return 'andere'


def walk(value, path, out):
    """Every path of the document with the type of its value; lists as []."""
    out[(path, type(value).__name__)] += 1
    if isinstance(value, dict):
        for key, inner in value.items():
            walk(inner, f'{path}.{key}' if path else str(key), out)
    elif isinstance(value, list):
        for inner in value:
            walk(inner, path + '[]', out)


def tree(value, path, lines):
    """The tree of one document without values: types, lengths, and of an address only its form."""
    if isinstance(value, dict):
        lines.append(f'{path or "(wurzel)"}: dict, {len(value)} Schluessel')
        for key, inner in value.items():
            tree(inner, f'{path}.{key}' if path else str(key), lines)
    elif isinstance(value, list):
        lines.append(f'{path}: list, {len(value)} Elemente')
        for index, inner in enumerate(value[:5]):
            tree(inner, f'{path}[{index}]', lines)
    elif isinstance(value, str):
        scheme, host, shape = form(value)
        if scheme != '-':
            lines.append(f'{path}: str, Adresse {scheme}://{host}{shape}')
        elif path.endswith(('.rel', '.type')):
            lines.append(f'{path}: str, Wert {value[:60]}')
        else:
            lines.append(f'{path}: str, {len(value)} Zeichen')
    else:
        lines.append(f'{path}: {type(value).__name__}')


def uuids(text):
    return {u.lower() for u in UUID.findall(text)} if isinstance(text, str) else set()


def csv(header, rows):
    print(';'.join(header))
    for row in sorted(rows, key=lambda row: tuple(str(cell) for cell in row)):
        print(';'.join(str(cell).replace(';', ',') for cell in row))


def report(what, finds):
    """finds: (state, reason, document or None) of every find of the source."""
    docs = [(s, r, d) for s, r, d in finds if isinstance(d, dict)]
    newest = [d.get('newest') if isinstance(d.get('newest'), dict) else {} for _, _, d in docs]
    if what == 'ueberblick':
        rows = [('funde', '', len(finds)), ('rohantwort_lesbar', '', len(docs)),
                ('rohantwort_fehlt', '', len(finds) - len(docs))]
        rows += [('zustand', f'{s}/{r}', n) for (s, r), n in Counter((s, r) for s, r, _ in finds).items()]
        rows += [('eintraege_je_fund', k, n) for k, n in Counter(d.get('count') for _, _, d in docs).items()]
        rows += [('titel_ohne_datum_je_fund', k, n)
                 for k, n in Counter(d.get('titles_total') for _, _, d in docs).items()]
        rows += [('stichtage_je_fund', k, n)
                 for k, n in Counter(len(d.get('states') or ()) for _, _, d in docs).items()]
        rows += [('titelform_neuester', k, n) for k, n in Counter(title_class(e.get('title')) for e in newest).items()]
        codes = [e.get('code') for e in newest]
        rows += [('kennung_vorhanden', 'ja' if c else 'nein', n) for c, n in Counter(bool(c) for c in codes).items()]
        rows += [('kennung_passt_CODE', 'ja' if ok else 'nein', n)
                 for ok, n in Counter(bool(isinstance(c, str) and CODE.fullmatch(c)) for c in codes if c).items()]
        rows.append(('kennungen_verschieden', '', len({c for c in codes if c})))
        spaces = [e.get('namespace') for e in newest]
        rows += [('namensraum_vorhanden', 'ja' if s else 'nein', n)
                 for s, n in Counter(bool(s) for s in spaces).items()]
        rows.append(('namensraeume_verschieden', '', len({s for s in spaces if s})))
        rows.append(('feedtitel_verschieden', '', len({d.get('feed_title') for _, _, d in docs})))
        csv(('was', 'auspraegung', 'funde'), rows)
    elif what == 'felder':
        out = Counter()
        for _, _, d in docs:
            walk(d, '', out)
        csv(('pfad', 'typ', 'anzahl'), [(p, t, n) for (p, t), n in out.items()])
    elif what == 'links':
        out = Counter()
        for e in newest:
            for link in e.get('links') or ():
                if isinstance(link, dict):
                    out[(link.get('rel'), link.get('type'), *form(link.get('href')))] += 1
        csv(('rel', 'type', 'schema', 'host', 'pfad', 'anzahl'), [(*k, n) for k, n in out.items()])
    elif what == 'kennungen':
        out = Counter()
        for e in newest:
            for field in ('code', 'namespace'):
                value = e.get(field)
                fits = 'ja' if isinstance(value, str) and CODE.fullmatch(value) else 'nein'
                out[(field, *form(value), fits)] += 1
        csv(('feld', 'schema', 'host', 'pfad', 'passt_CODE', 'anzahl'), [(*k, n) for k, n in out.items()])
    elif what == 'bezug':
        # Whether the uuid of the code reappears in a link of the same entry, per rel and type.
        out = Counter()
        for e in newest:
            mine = uuids(e.get('code'))
            for link in e.get('links') or ():
                if not isinstance(link, dict):
                    continue
                theirs = uuids(link.get('href'))
                same = 'keine uuid' if not mine or not theirs else ('gleich' if mine & theirs else 'verschieden')
                out[(link.get('rel'), link.get('type'), same)] += 1
        csv(('rel', 'type', 'uuid_der_kennung_im_link', 'anzahl'), [(*k, n) for k, n in out.items()])
    elif what == 'baum':
        picked = {}
        for d, e in zip((d for _, _, d in docs), newest):
            picked.setdefault(title_class(e.get('title')), d)
        examples = [picked[k] for k in ('kachel', 'serie') if k in picked] or [d for _, _, d in docs]
        for index, d in enumerate(examples[:2], start=1):
            print(f'== Beispiel {index}')
            lines = []
            tree(d, '', lines)
            print('\n'.join(lines))
    else:
        raise SystemExit(f'unbekannt: {what}')


def main(what):
    import psycopg
    with psycopg.connect() as conn:
        conn.read_only = True
        rows = conn.execute(
            'SELECT s.state, coalesce(s.reason, %s), r.raw_gzip FROM public.earthx_record_state s'
            ' LEFT JOIN public.earthx_raw_record r USING (source_id, source_key)'
            ' WHERE s.source_id = %s ORDER BY s.source_key', ('', 'bev-atom')).fetchall()
    finds = []
    for state, reason, packed in rows:
        try:
            document = None if packed is None else json.loads(gzip.decompress(packed))
        except (OSError, ValueError):
            document = None
        finds.append((state, reason, document))
    report(what, finds)


if __name__ == '__main__':
    main(sys.argv[1])
'@
$files = [ordered]@{
    'ueberblick' = 'ueberblick.csv'
    'felder'     = 'felder.csv'
    'links'      = 'links.csv'
    'kennungen'  = 'kennungen.csv'
    'bezug'      = 'bezug.csv'
    'baum'       = 'baum.txt'
}
foreach ($what in $files.Keys) {
    Write-Host "Lese $what ..."
    $lines = $py | docker compose --profile harvest run --rm --no-deps -T --entrypoint python harvest - $what
    if ($LASTEXITCODE -ne 0) { throw "python endete mit Exit-Code $LASTEXITCODE bei $what" }
    $lines | Set-Content -Encoding UTF8 (Join-Path $out $files[$what])
    Write-Host ('{0,-11} {1} Zeilen' -f $what, @($lines).Count)
    $lines | ForEach-Object { Write-Host "  $_" }
}
Write-Host "Fertig: $out"
```
<!-- /local-check -->

### 25.6 Was beim nächsten Lauf mit den 672 Funden passiert

- **Ohne Fix:** nichts. Hash und `extractor_version` sind gleich, jeder Fund zählt als unverändert.
- **Mit Fix:** Jede Änderung an `atom.py`, `extract.py` oder `links.py` (oder an `catalog_page`) ändert die
  `extractor_version` (`_code_fingerprint`). Dann:
  - `_settle` leitet die 672 am Ende **jedes** Laufs aus ihren gespeicherten Rohantworten neu ab, ohne Anfrage. Das gilt
    auch für einen Lauf, den `host_resting` vor dem Feed stoppt (`run_harvest` ruft `_settle` außer bei
    `lease_expired` immer auf).
  - Ein voller Lauf liest den Feed. Funde mit gleichem Schlüssel werden neu bewertet. Funde, deren Schlüssel der
    vollständig gelesene Feed nicht mehr nennt, werden `gone` (`mark_gone`).
- **Folge je Weg** (F23, F24):
  - **Nur der Link** (F23 ohne F24): Die Schlüssel bleiben. Bis zu 672 Funde werden `extracted` und kämen als gelistete
    Einträge in den Bericht. Deshalb nicht ohne F24.
  - **Neue Gruppierung** (F24 = 1 oder 2): Es entstehen neue Schlüssel. Die alten 672 werden im ersten vollständigen
    Lauf `gone` (Übergang `invalid` → `gone`). Einträge gibt es keine, also wird nichts verborgen. **Bedingung für
    den Fix:** `_settle` darf die alten Einzel-Rohantworten mit dem neuen Extraktor nicht gültig machen, sonst wären
    sie bis zum nächsten vollständigen Lauf gültige Kacheln. Ein Test deckt das ab.
  - **Abschalten** (F24 = 3): Es gibt keinen Lauf. Die 672 bleiben `invalid`, sichtbar wird nichts.

### 25.7 Fragen an Otto (beantwortet in 25.9)

**F23 — Link „Source“ der BEV-Funde**
1. Der DOI der Kennung wird Link (Datensatzseite über `doi.org`, die Linkprüfung entscheidet) und `doi` des Fundes.
   Gilt, wenn `kennungen.csv` die Form `doi.org/##.#####/{uuid}` zeigt **(Empfehlung)**.
2. Katalogseite aus der UUID des `describedby`-Links. Gilt, wenn `bezug.csv` `gleich` zeigt.
3. Am Link ändert sich nichts, nur F24.

**F24 — Ein Fund je Eintrag (Kachel × Modell × Stichtag)?** Gilt, wenn `eintraege_je_fund` 1 zeigt.
1. Reihen bilden: Die Einträge eines Modells werden ein Fund, also 2 Funde (DTM, DSM). Kennung und Link kommen vom
   neuesten Eintrag der Reihe **(Empfehlung)**.
2. Ein Fund für den ganzen Dienst, wie in M5-21 §8 gedacht.
3. bev-atom abschalten (`enabled: false`), wie M5-21 F7 = 1 für Kacheln mit eigener Kennung vorsah. `bev-als-dgm` führt
   DTM schon voll, DSM bliebe ungelistet.

Reicht die Ausgabe für den Fix nicht, weil der Fix Teile des XML braucht, die `_entry` verwirft: Dann schlage ich einen
zweiten Block vor. Er liest nur die Datei von Ottos Mitschnitt vom 28.11. und ruft keine Quelle ab. Nach Bestätigung
berichtige ich den Kopf von `bev-atom.yaml` und den Satz „ein einziger Bezeichner“ in M5-21 §8.

### 25.8 Ausgabe von `bev-atom-roh` (Otto, 19.12.2026, Stand `35e0f801`)

- 672 Funde, alle Rohantworten lesbar, je Fund 1 Eintrag, 1 Stichtag, 1 Titel ohne Datum; alle `invalid`/`no_link`.
- Titelform des neuesten Eintrags: 660 `kachel`, 12 `serie`.
- Kennung: 672 vorhanden, alle verschieden, Form `https://doi.org/##.#####/{uuid}`, passt nicht zu `_CODE`; Namensraum
  immer leer.
- Links je Fund genau zwei:
  - `describedby` `application/xml`: eine CSW-Anfrage mit `id`;
  - `alternate` `application/atom+xml`: der Dataset-Feed mit `spatial_dataset_identifier_code`.

  In beiden steht die UUID der Kennung (`gleich` 672 von 672). Keinen Link mit `text/html`.
- Felder wie in 25.2 beschrieben, ein Feed-Titel.

Damit ist H1 bestätigt, und M5-21 §8 („ein einziger Bezeichner für alle 672“) ist widerlegt. Die Erwartung aus 25.5 traf
in allen Punkten zu.

### 25.9 Antworten Otto (19.12.2026)

- **F24 (neu gefasst):** Nur die Einträge mit Titelform „serie“ werden Funde, gruppiert je Modell (DTM, DSM) über den
  Titel ohne Stichtag. Die Stichtage sind die Stände des Fundes (`states`). Das ergibt 2 Funde. Einträge mit Titelform
  „kachel“ werden keine Funde und zählen nicht als ungültig. Sie gelten als übersprungen, mit eigenem Grund und ihrer
  Zahl im Bericht des Laufs. Die Regel gilt nur für bev-atom; keine andere Quelle ändert sich (Test).
- **F23 = 1:** `doi` und Link „Source“ des Fundes sind der DOI des neuesten Serien-Eintrags des Modells. Es gibt keinen
  Link auf eine einzelne Kachel.
- **Zusätzlich:**
  - Ein Test zeigt: Die alten 672 Einzel-Rohantworten werden nach dem Fix nicht gültig, und sie enden im ersten
    vollständigen Lauf als `gone`. Verborgen wird nichts, denn es gibt keine Einträge.
  - Die Lizenzangabe (`rights`, 75 Zeichen) wird nicht umgedeutet. Greift keine Regel, wartet der Fund auf Otto
    (`needs_rule`).
  - Ein Prüfblock für den Lauf danach.

### 25.10 Umsetzung

- **Quellen-Einstellung** `filter.series_prefix` einer `inspire-atom`-Quelle (`catalog/sources.py`): `null` oder ein
  Wort aus Buchstaben, Ziffern und `-`, höchstens 50 Zeichen. `bev-atom.yaml` setzt `series_prefix: Serie`. Ohne die
  Einstellung bleibt alles wie bisher.
- **`discovery/atom.py`:**
  - `feed_pages` nimmt bei gesetztem Präfix nur Einträge, deren Titel das Präfix ist oder mit Präfix und Leerzeichen
    beginnt („Serienmodell …“ zählt nicht).
  - `group_series` gruppiert sie über den Titel ohne Datum, unabhängig von der Kennung. Der Schlüssel hat die bekannte
    Form `t-…`.
  - Jeder andere Eintrag wird `(None, Skipped("not_series"))`.
  - `summarize` setzt bei einer Serien-Quelle `series: true` in die Rohantwort.
- **`extract_dataset` bei einer Serien-Quelle:**
  - Eine Rohantwort ohne `series: true` ist `Invalid("shape")`. Das sind die alten Einzel-Rohantworten: Kein Lauf macht
    sie gültig, auch nicht `_settle` in einem Lauf, der vor dem Feed stoppt. „shape“ ist einer der vier Gründe, die
    Migration 024 erlaubt, also braucht es keine Migration.
  - Ist die Kennung des neuesten Eintrags ein DOI unter `https://doi.org/`, wird sein Name `doi`. Die Adresse
    `https://doi.org/<name>` wird der erste Kandidat für den Link „Source“ (Rang 2, Datensatzseite).
  - Eine Kennung in anderer Form (`http`, `dx.doi.org`, mit Query, kein `10.`) gibt keinen DOI. Dann gelten die
    bisherigen Kandidaten.
  - Rechte, Titel, Stände, Box und Distributionen werden wie bisher gebildet. Die Rechte stehen wörtlich in
    `licence_statements`; eingestuft wird im Bericht nach Ottos Regeln.
- **`discovery/harvest.py`:** `Skipped` zählt je Grund in `HarvestResult.skipped`. Die Zeile des Laufs nennt
  „übersprungen (keine Serie) <n>“. Ohne Kennung Übersprungenes zählt wie bisher getrennt (`without_key`).
- **Andere Quellen:** Die `extractor_version` der anderen Protokolle liest weder `atom.py` noch `sources.py` oder
  `harvest.py`; der Test liest die Dateien mit. `extract.py`, `links.py`, `stac.py` und `ckan.py` sind unverändert.
  Damit wird kein Fund einer anderen Quelle neu bewertet.
- **Tests:**
  - `tests/earthx/discovery/series_feed.py`: synthetischer Feed im Aufbau aus 25.8. Je Eintrag ein eigener DOI, kein
    Namensraum, `describedby` als CSW-Anfrage, `alternate` als Dataset-Feed, beide mit der UUID der Kennung. Dazu
    Kachel- und Serientitel, Rechte mit 75 Zeichen; Hosts, DOI-Präfix und UUIDs erfunden.
  - `test_atom_series.py`:
    - 2 Funde, Kacheln übersprungen;
    - DOI des neuesten Serien-Eintrags als `doi` und Link, auch bei umgekehrter Reihenfolge im Feed;
    - keine UUID einer Kachel im Fund;
    - Rechte wörtlich;
    - alte Einzel-Rohantworten `no_link` ohne Regel, `shape` mit Regel;
    - eine ATOM-Quelle ohne Einstellung wie bisher;
    - Kennungen, die kein DOI sind;
    - Titel, die nur ähnlich aussehen;
    - ein Feed ohne Serie;
    - Fingerabdruck der anderen Protokolle.
  - `test_sources.py`: Werte von `series_prefix`, gültige und ungültige.
  - `integration/test_harvest_feeds.py`, der Weg gegen Postgres:
    1. alter Lauf mit 18 Einzel-Funden `no_link`;
    2. neue Version und ruhender Host: 0 Anfragen, 18 neu abgeleitet, alle `invalid`/`shape`, keine Einträge;
    3. vollständiger Lauf: 2 neu, 18 `gone`, 12 übersprungen, keine Einträge, Zeile ohne Adresse;
    4. Bericht mit leeren Regeln: 2 Einträge `needs_rule`;
    5. nächster Lauf: 2 unverändert.

### 25.11 Was beim nächsten Lauf mit den 672 Funden passiert

`atom.py` ist geändert, also ändert sich die `extractor_version` von bev-atom (nur von bev-atom, 25.10).

- **Der Lauf liest den Feed** (bev-atom läuft jedes Mal voll, `full_every_days: 1`, 1 Anfrage):
  - 2 neue Funde `t-…`, je mit den Ständen der Serie (nach M5-09 sechs: 2019, 2021–2025).
  - Link `https://doi.org/…` des neuesten Serien-Eintrags; `doi` gesetzt.
  - Die 660 Kacheln werden übersprungen: „übersprungen (keine Serie) 660“.
  - Die 672 alten Schlüssel `c-…` nennt der vollständig gelesene Feed nicht mehr. `mark_gone` setzt sie auf `gone`
    (Übergang `invalid` → `gone`, 672). Neu bewertet werden sie davor nicht, weil `_settle` nach `mark_gone` läuft und
    `gone` auslässt.
  - Einträge gibt es keine, also wird nichts verborgen.
- **Der Lauf stoppt vor dem Feed** (ruhender Host, Fehler, robots): `_settle` leitet die 672 aus ihren Rohantworten neu
  ab. Sie werden `invalid`/`shape` (672 Übergänge `no_link` → `shape`), nicht gültig. Der nächste vollständige Lauf
  setzt sie auf `gone`.
- **Danach:**
  - Der Bericht bildet 2 Einträge.
  - Die Rechte („Der öffentliche Zugang …“, 75 Zeichen) stehen wörtlich darin. Weder `terms.yaml` noch
    `not_a_licence.yaml` nennt diesen Text. Ohne Regel ist das `needs_rule` und wartet auf Otto.
  - Ob der DOI-Link besteht, entscheidet die Linkprüfung (25.14). Ohne Bestehen wird nichts sichtbar.
- **Risiko:** M5-09 F6 nennt für die Serie keinen DOI. Der Feed trägt aber auch für die 12 Serien-Einträge eine Kennung
  in DOI-Form (25.8). Löst sie nicht auf, besteht der Link die Prüfung nicht, und die Funde bleiben unsichtbar. Dann
  braucht es eine neue Frage an Otto.

### 25.12 Prüfblock `bev-atom-nach`

Für den ersten Lauf von bev-atom nach dem Merge. Liest nur die lokale Datenbank, ruft keine Quelle ab, wie
`bev-atom-roh` (Dienst `harvest`, `run --rm --no-deps`, `read_only`). Die Zahl der übersprungenen Kacheln steht nur in
der Zeile des Laufs („übersprungen (keine Serie) 660“), nicht in der Datenbank.

| Datei | Inhalt |
|---|---|
| `zustand.csv` | Funde nach Schlüsselform (`alt-kennung` = `c-…`, `serie` = `t-…`), Zustand, Grund |
| `funde.csv` | je Fund außer `gone`: Schlüsselform, Zustand, Grund, Titel ohne Stichtag, Zahl der Stände, Host des Links, `doi` ja/nein |
| `laeufe.csv` | die letzten 5 Läufe von bev-atom (ohne Nummern) |
| `eintraege.csv` | Einträge der Quelle nach Zustand, Urteil und Wartegrund |

Erwartung nach einem vollständigen Lauf:
- `zustand.csv`: `alt-kennung;gone;;672` und `serie;extracted;;2`.
- `funde.csv`: zwei Zeilen „Serie ALS DTM Höhenraster 1m“ und „Serie ALS DSM Höhenraster 1m“ (F25), je 6 Stände, Host
  `doi.org`, `doi` ja.
- `laeufe.csv`: oben ein Lauf `full`/`done` mit 1 Anfrage, neu 2, weg 672.
- `eintraege.csv`: leer vor dem Bericht. Nach dem Bericht 2 mit `needs_rule`, bis Otto die Rechte einstuft.

Aufruf (nach dem Harvest-Lauf):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 590 -Name bev-atom-nach
```

<!-- local-check:bev-atom-nach -->
```powershell
$ErrorActionPreference = 'Stop'
$py = @'
import gzip
import json
import re
import sys
from urllib.parse import urlsplit

DATES = re.compile(r'\b(?:[0-9]{1,2}[.][0-9]{1,2}[.][0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2})\b')
FORM = ("CASE WHEN s.source_key LIKE 'c-%%' THEN 'alt-kennung' WHEN s.source_key LIKE 't-%%' THEN 'serie'"
        " ELSE 'andere' END")


def csv(header, rows):
    print(';'.join(header))
    for row in rows:
        print(';'.join(str(cell).replace(';', ',') for cell in row))


def raw_of(packed):
    try:
        return json.loads(gzip.decompress(packed)) if packed is not None else {}
    except (OSError, ValueError):
        return {}


def main(what):
    import psycopg
    with psycopg.connect() as conn:
        conn.read_only = True
        if what == 'zustand':
            rows = conn.execute(
                f'SELECT {FORM}, s.state, coalesce(s.reason, %s), count(*) FROM public.earthx_record_state s'
                ' WHERE s.source_id = %s GROUP BY 1, 2, 3 ORDER BY 1, 2, 3', ('', 'bev-atom')).fetchall()
            csv(('schluessel', 'zustand', 'grund', 'funde'), rows)
        elif what == 'funde':
            rows = conn.execute(
                f'SELECT {FORM}, s.state, coalesce(s.reason, %s), s.extracted, r.raw_gzip'
                ' FROM public.earthx_record_state s LEFT JOIN public.earthx_raw_record r USING (source_id, source_key)'
                " WHERE s.source_id = %s AND s.state <> 'gone' ORDER BY 1, 2", ('', 'bev-atom')).fetchall()
            out = []
            for form, state, reason, extracted, packed in rows:
                raw = raw_of(packed)
                newest = raw.get('newest') if isinstance(raw.get('newest'), dict) else {}
                extracted = extracted if isinstance(extracted, dict) else {}
                title = extracted.get('title') or DATES.sub(' ', str(newest.get('title') or ''))
                title = re.sub(r'\s+', ' ', title).strip()
                link = extracted.get('source_url')
                host = (urlsplit(link).hostname or '-') if isinstance(link, str) else '-'
                states = len(raw.get('states') or ())
                out.append((form, state, reason, title[:120], states, host, 'ja' if extracted.get('doi') else 'nein'))
            csv(('schluessel', 'zustand', 'grund', 'titel_ohne_stichtag', 'staende', 'link_host', 'doi'), out)
        elif what == 'laeufe':
            rows = conn.execute(
                "SELECT to_char(started_at, 'YYYY-MM-DD HH24:MI'), kind, status, coalesce(stop_reason, %s), requests,"
                ' found_new, found_changed, found_unchanged, invalid, gone FROM public.earthx_harvest_run'
                ' WHERE source_id = %s ORDER BY started_at DESC LIMIT 5', ('', 'bev-atom')).fetchall()
            csv(('start', 'art', 'status', 'stop_reason', 'anfragen', 'neu', 'geaendert', 'unveraendert', 'ungueltig',
                 'weg'), rows)
        elif what == 'eintraege':
            rows = conn.execute(
                'SELECT state, verdict, coalesce(waiting_reason, %s), count(*) FROM public.earthx_listed_entry'
                ' WHERE source_id = %s GROUP BY 1, 2, 3 ORDER BY 1, 2, 3', ('', 'bev-atom')).fetchall()
            csv(('zustand', 'urteil', 'wartet_auf', 'eintraege'), rows)
        else:
            raise SystemExit(f'unbekannt: {what}')


if __name__ == '__main__':
    main(sys.argv[1])
'@
$files = [ordered]@{
    'zustand'   = 'zustand.csv'
    'funde'     = 'funde.csv'
    'laeufe'    = 'laeufe.csv'
    'eintraege' = 'eintraege.csv'
}
foreach ($what in $files.Keys) {
    Write-Host "Lese $what ..."
    $lines = $py | docker compose --profile harvest run --rm --no-deps -T --entrypoint python harvest - $what
    if ($LASTEXITCODE -ne 0) { throw "python endete mit Exit-Code $LASTEXITCODE bei $what" }
    $lines | Set-Content -Encoding UTF8 (Join-Path $out $files[$what])
    Write-Host ('{0,-10} {1} Zeilen' -f $what, @($lines).Count)
    $lines | ForEach-Object { Write-Host "  $_" }
}
Write-Host "Fertig: $out"
```
<!-- /local-check -->

### 25.13 F25 (beantwortet)

**F25 — Titel der Serien-Funde.** `title_without_dates` nimmt nur das Datum weg. Der Titel heißt deshalb „Serie ALS DTM
Höhenraster 1m Stichtag“, mit „Stichtag“ ohne Datum.
1. Bleibt so **(Empfehlung: keine Titelregel für eine einzelne Quelle)**
2. Bei Serien-Quellen wird ein „Stichtag“ ohne Datum am Ende des Titels entfernt

**F25 = 2 (Otto, 19.12.2026):** Bei Quellen mit `series_prefix` wird ein „Stichtag“ ohne Datum am Ende des gruppierten
Titels entfernt, auch mit Leerzeichen oder Satzzeichen davor. Das ergibt „Serie ALS DTM Höhenraster 1m“ bzw. „Serie ALS
DSM Höhenraster 1m“. Andere Quellen bleiben unverändert.

Umsetzung: `_title` in `atom.py` nimmt bei einer Serien-Quelle `_BARE_DAY_WORD` vom Ende des Titels ohne Datum: das Wort
„Stichtag“ (Groß- und Kleinschreibung gleich) mit Leerzeichen und `-,;:.` davor und danach. Ein „Stichtag“ mitten im
Titel oder als Teil eines Wortes („Stichtagsmodell“) bleibt. Der Schlüssel des Fundes ändert sich nicht, er kommt aus
dem Titel ohne Datum. Tests in `test_atom_series.py`:
- die Formen „… 1m Stichtag 15.09.2025“, „… 1m, Stichtag: …“, „… 1m - stichtag …“ und „… 1m; Stichtag 2025-09-15“;
- „Stichtag“ mitten im Titel und in einem Wort;
- eine ATOM-Quelle ohne Einstellung behält „… 1m Stichtag“.

### 25.14 Linkprüfung des DOI-Links (aus dem Code)

Frage von Otto: Lässt die Linkprüfung den Weg `doi.org` → `data.bev.gv.at` zu, einen Host-Wechsel durch Weiterleitung?

**Ja, in zwei Runden** (`discovery/linkcheck.py`, `check_links`, innere Funktion `pages`; Modulkopf: „A redirect to
another host is allowed (`doi.org` → the provider)“):
1. **Runde 1:** Die Erlaubnisliste des Gateways sind genau die Hosts der fälligen Links, hier `doi.org`.
   - `gateway` folgt Weiterleitungen selbst (`max_redirects=5`) und prüft jeden Schritt mit `inspect_url` gegen die
     Erlaubnisliste.
   - Die Weiterleitung nach `data.bev.gv.at` wird abgelehnt (`UrlRejected` „host is not on the allowlist“). Die
     Prüfung wertet das als `unchecked`/`redirect_host` und merkt sich den Ziel-Host.
2. **Runde 2:** Die gelernten Hosts kommen dazu (höchstens `max_redirect_hosts`, in `linkcheck.yaml` 200). Die Links
   werden noch einmal geprüft, jetzt bis zur Seite beim Anbieter.

Für `data.bev.gv.at` gelten dabei die Zeile in `hosts.yaml` (`interval_s` 0,5, für den Harvest aber mindestens 1 s,
Timeout 30 s) und `robots.txt`. `doi.org` hat keine Zeile, also gilt die Vorgabe: eine Verbindung und 1 s Abstand.
Den Weg deckt schon ein Test ab: `test_a_run_checks_each_link_through_the_gateway_and_learns_where_a_redirect_leads`
in `test_linkcheck.py` (DOI-Host → Anbieter, zweite Runde mit dem gelernten Host). In der zweiten Runde verlangt die
Seite beim Anbieter Folgendes:
- `200` nach den Weiterleitungen und eine Textseite (HTML, XML, JSON oder Text);
- keine Startseite des Hosts, keine Login- und keine Fehlerseite;
- auf der Seite steht der Titel des Eintrags (nach F25 „Serie ALS DTM Höhenraster 1m“, mit dem Anteil
  `title_word_share`) oder eine Kennung des Fundes. Kennungen sind der Schlüssel `t-…` (steht nie auf der Seite) und
  `doi:<name>` aus `dedupe.py`, also der DOI-Name, ab `min_identifier_chars` Zeichen.

**Wenn es nicht besteht**, wird der Eintrag nicht sichtbar. Ein neuer Eintrag bleibt in Prüfung, ein veröffentlichter
wird `link_hidden`. Am Fund, am Stapel und an anderen Quellen ändert sich nichts; das Ergebnis steht als Code in
`earthx_link_check`. Je nach Grund:

| Fall | Ergebnis | Was danach geschieht |
|---|---|---|
| Die Weiterleitung führt über einen dritten Host weiter | `unchecked`/`redirect_host` | Es gibt keine dritte Runde. Die Prüfung lernt den Host im nächsten Lauf neu; ein unveränderter Weg mit drei Hosts bleibt dauerhaft ungeprüft. |
| `robots.txt` von `doi.org` oder `data.bev.gv.at` sperrt den Pfad | `unchecked`/`robots` | Der Link ist bei jedem Lauf wieder fällig und bleibt unsichtbar. Eine Ausnahme kann nur Otto beschließen. |
| Mehr als 5 Weiterleitungen | `failed`/`too_many_redirects` | Ein Eintrag in Prüfung ist bei jedem Lauf wieder fällig. |
| Der DOI ist nicht registriert (`404`) | `failed`/`http_404` | Wie oben. Das ist der Fall aus dem Risiko in 25.11: Es braucht eine neue Frage an Otto. |
| `429`, `5xx`, keine Antwort, ruhender Host | `unchecked` | Wieder fällig im nächsten Lauf. |
| Die Seite lädt Titel und DOI erst per Skript (z. B. eine GeoNetwork-Oberfläche) | `failed`/`no_title` | Bleibt unsichtbar. Abhilfe wäre eine Linkform in `link_forms` mit Prüfung über eine API (§23.2); dafür braucht es eine Frage an Otto mit belegter Form der Seite. |
| Die Weiterleitung endet auf der Startseite des Hosts | `failed`/`start_page` | Bleibt unsichtbar. |

Wohin der DOI auflöst und ob Titel oder DOI auf der Zielseite stehen, ist aus der Sitzung nicht prüfbar (`adr/0002`).
Das zeigt erst Ottos Lauf. `bev-atom-nach` liest die Linkprüfung nicht. Das Ergebnis steht in der Ausgabe von
`harvest-linkcheck` (Codes je Host und Grund).
