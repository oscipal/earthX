# M6-32 — robots.txt: Gruppen früherer Crawler-Tokens beachten

**Stand:** 18.12.2026, **Fassung 2, gebaut** im Draft-PR [#579](https://github.com/oscipal/earthX/pull/579). Antworten Otto in §6a (F1–F6 = 1), Bau und Abweichungen in §6b, Prüfungen in §8. **Aufgabe:** M6-32, Folgeaufgabe aus
`docs/plans/m6/m6-11-ausgehende-ip.md` Q1, §7f und §9; fällig vor dem ersten Harvest vom Server (`docs/betrieb.md` §10.2
N1, `docs/go-live.md` V3). **Stufe B.**

**Grundlage:** `backend/earthx/gateway/policy.py` (`product_token`, `Policy.robots_waived`, `user_agent_from_env`),
`backend/earthx/gateway/robots.py` (`RobotsRules.parse`), `backend/earthx/gateway/client.py` (`_check_robots`,
`_robots_for`, `_fetch_robots`, `robots_fingerprint`), `backend/earthx/catalog/display_checks.py` (`robots_memory`,
`remember_robots`), `backend/earthx/discovery/display_run.py` (`_read_robots`, `_fingerprint`),
`backend/earthx/discovery/harvest.py` (`_robots_line`), `deploy/proxy/about/crawler.html`, `deploy/check-secrets.sh`,
`compose.prod.yaml`, `docker-compose.yml`, `.env.prod.example`, `docs/betrieb.md` §10.2 N1 und §11, `docs/go-live.md` V3;
RFC 9309 §2.2.1 (Gruppen, Abgleich des Tokens), §2.2.2 (längste Regel), Crawl-delay ist dort keine Norm.

Belegstufen wie in `adr/0042`: **P** im Repo gelesen, **S** Doku bzw. Vorwissen, aus der Sitzung nicht geprüft, **A**
eigene Ableitung. Keine Quelle abgerufen (`adr/0002`). Die Namen der Tokens des Servers stehen nirgends in diesem Plan;
in den Beispielen heißen sie `Neu` (aktuelles Token) und `Alt` (früheres Token).

---

## 0. Kurzfassung

1. `gateway` liest heute in `robots.txt` nur die Gruppen des aktuellen Tokens (`product_token(user_agent)`), sonst `*`.
   Wechselt das Token (lokal das Token der Vorgabe in `policy.py`, auf dem Server `EARTHX_CRAWLER_AGENT`), fallen Regeln
   für das alte Token still weg [P].
2. **Vorschlag:** eine optionale Variable `EARTHX_CRAWLER_AGENT_FORMER` (Liste früherer Tokens, Form wie beim jetzigen
   Token), dazu automatisch das Token der lokalen Vorgabe aus dem Code (F1). Gruppen eines unserer Tokens gehen `*` vor;
   unter ihnen gilt die strengste Antwort, beim `Crawl-delay` der größte Wert (F2).
3. Der Fingerabdruck einer `robots.txt` umfasst künftig auch die Liste der Tokens, damit erinnerte Ablehnungen
   (`earthx_display_robots`) nach einer Änderung der Liste einmal neu geprüft werden (F3).
4. Ausnahmen (`robots_waived`, `robots_exception` der Quellen) bleiben unverändert (F4). Log nennt nur die Art der
   Gruppe (`group:former`), keinen Namen; die Seite `/about/crawler` nennt die früheren Tokens aus der Variablen (F5).
5. Bau in einem PR (F6).

## 1. Befund [P]

| Stelle | Stand heute | Folge für M6-32 |
|---|---|---|
| `policy.product_token` | Text vor dem ersten `/` oder Leerzeichen des User-Agent | bleibt das aktuelle Token |
| `policy.DEFAULT_USER_AGENT` | lokale Vorgabe, ihr Token ist der Projektname; steht schon öffentlich im Repo | Token früherer lokaler Läufe |
| `compose.prod.yaml` | `EARTHX_USER_AGENT` = `${EARTHX_CRAWLER_AGENT:?…}/${EARTHX_RELEASE_COMMIT:-dev} (+https://…/about/crawler)` über `x-db-env` und `x-measure` | auf dem Server ist das Token nur eine Variable |
| `robots.RobotsRules.parse(content, product)` | wählt alle Gruppen, deren `User-agent` gleich dem Token ist (klein geschrieben, also ohne Rücksicht auf Groß- und Kleinschreibung, RFC 9309 §2.2.1), fasst sie zu einer zusammen; ohne solche Gruppe `*`; `Crawl-delay` = größter Wert der gewählten Gruppen; `group` = `product`, `star` oder `none` | Stelle der Änderung |
| `client._fetch_robots` | ruft `parse` mit `product_token(self._policy.user_agent)`; Fingerabdruck = SHA-256 nur des Inhalts; `Crawl-delay` über `MAX_CRAWL_DELAY_S` (30 s) lässt den Host für den Lauf ruhen | einzige Stelle, an der ein Token in die Prüfung geht |
| `client._check_robots` | Pfad erlaubt → weiter; sonst `Policy.robots_waived(host, path)` → weiter und merken; sonst `RobotsDisallowed(rule=("group:<art>", …))` | Ausnahme greift nach der Prüfung, gleich welche Gruppe ablehnt |
| `display_run`, `display_checks` | merkt je Host den Fingerabdruck einer `robots.txt`, die etwas abgelehnt hat (`earthx_display_robots`), und prüft den Host erst wieder, wenn sich der Fingerabdruck ändert (A3b F17) | eine Änderung der Tokens ändert heute den Fingerabdruck nicht |
| `harvest._robots_line` | Bericht nennt nur die Ausnahme der Quelle, kein Token | unverändert |
| Wege mit `robots.txt` | Harvest, Register, Linkprüfung, Anzeige-Probe, Kartenbilder, Vektordateien; alle über `gateway` | eine Änderung in `gateway` gilt für alle |
| `deploy/proxy/about/crawler.html` | „We match groups against the token `<Token>`, else `*`.“ | Text anpassen |
| `check-secrets.sh` | `EARTHX_CRAWLER_AGENT`: `^[A-Za-z_-]+$`, 1 bis 32 Zeichen, eigene Meldung für einen Punkt | dieselbe Form für jedes frühere Token |

## 2. Vorschlag

### 2.1 Woher die früheren Tokens kommen (F1)

**Empfehlung (F1 = 1):** zwei Quellen, zusammengeführt in `gateway`:

- **Variable `EARTHX_CRAWLER_AGENT_FORMER`**, optional, durch Komma getrennt, leer = keine. Der Name enthält kein Wort aus
  `SECRET_WORDS` (`…_TOKEN` zählte als Secret, §7f von M6-11). `gateway` liest sie direkt (wie
  `EARTHX_BLOCKED_HOSTS_FILE`), als neues Feld `Policy.former_tokens` mit `default_factory`; jeder Prozess prüft sie
  beim Start, die Meldung nennt die Variable, nie den Wert.
- **Das Token der lokalen Vorgabe**, abgeleitet aus `product_token(DEFAULT_USER_AGENT)`, gilt immer als früheres Token,
  wenn es nicht das aktuelle ist. Es steht schon öffentlich im Repo; es kommt kein neuer Name hinzu. So braucht der
  erste Wechsel (lokal → Server) keinen Handgriff in `compose.env`.

**Öffentlich oder nicht:** Die Tokens des Servers (aktuell und früher) stehen nur in `compose.env`, nie im Repo, wie
`EARTHX_CRAWLER_AGENT` (Go-Live N1). Das Token der lokalen Vorgabe ist schon öffentlich.

**Form**, in `gateway` und in `check-secrets.sh` gleich: jedes Token `^[A-Za-z_-]+$`, 1 bis 32 Zeichen (RFC 9309
§2.2.1), damit auch nie `*`; höchstens 8 Tokens; keine Doppelten (ohne Rücksicht auf Groß- und Kleinschreibung);
Leerzeichen um ein Komma sind erlaubt, ein leeres Element zwischen zwei Kommas nicht.

**Gleich dem aktuellen Token:** `gateway` lässt ein solches früheres Token still weg (lokal ist das Token der Vorgabe
das aktuelle); `check-secrets.sh` meldet es als Fehler, weil auf dem Server dann ein Wechsel halb gemacht ist.

Andere Wege (nicht empfohlen): (2) nur die Variable, Otto trägt das Token der lokalen Läufe bei N1 selbst ein; ein
vergessener Eintrag hebt die alten Regeln still auf. (3) Datei im Repo: brächte die Tokens des Servers ins öffentliche
Repo. (4) Liste fest im Code: dasselbe, und jeder spätere Wechsel bräuchte einen Commit mit dem Namen.

### 2.2 Wie die Gruppen zusammenwirken (F2)

**Empfehlung (F2 = 1):** „unsere Gruppen“ sind alle Gruppen, deren `User-agent` eines unserer Tokens nennt (aktuell oder
früher, ohne Rücksicht auf Groß- und Kleinschreibung). Gibt es mindestens eine, gilt `*` nicht (RFC 9309 §2.2.1: `*`
nur ohne passende Gruppe; wir sind ein Crawler mit mehreren Namen). Unter unseren Gruppen wird **jedes Token für sich**
ausgewertet (seine Gruppen zusammengefasst, längste Regel, `Allow` bei Gleichstand wie heute); ein Pfad ist nur erlaubt,
wenn ihn jedes Token mit eigener Gruppe erlaubt. Ohne unsere Gruppen gilt `*`, ohne `*` ist alles erlaubt (wie heute).

So geht keine Regel verloren, die ein Betreiber für ein altes Token geschrieben hat: weder ein `Disallow` noch ein
`Allow`, mit dem er gerade uns von einem `Disallow` für `*` ausnimmt.

**`Crawl-delay`:** der größte Wert aus allen Gruppen, die gelten (unsere, sonst `*`). Liegt er über 30 s
(`MAX_CRAWL_DELAY_S`), ruht der Host für den Lauf wie heute, gleich aus welcher Gruppe der Wert kommt.

**Beispiele** (`Alt: Disallow: /` heißt eine Gruppe `User-agent: Alt` mit `Disallow: /`; Pfad `/api/x`; „heute“ = Token `Neu` ohne Liste; Spalten 1–4 = Antworten zu F2):

| `robots.txt` | heute | 1 (Empf.) | 2 | 3 | 4 |
|---|---|---|---|---|---|
| a) `Alt: Disallow: /`; `*: Allow: /` | erlaubt | **abgelehnt** (former) | abgelehnt | abgelehnt | abgelehnt |
| b) `Neu: Allow: /`; `Alt: Disallow: /api` | erlaubt | **abgelehnt** (former) | abgelehnt | erlaubt | abgelehnt |
| c) `Neu: Allow: /api`; `Alt: Disallow: /api` | erlaubt | **abgelehnt** (former) | abgelehnt | erlaubt | erlaubt (Gleichstand) |
| d) `*: Disallow: /`; `Alt: Allow: /` | abgelehnt | **erlaubt** | abgelehnt | erlaubt | erlaubt |
| e) `Neu: Crawl-delay: 5`; `Alt: Crawl-delay: 20` | 5 s | **20 s** | 20 s | 5 s | 20 s |
| f) `Alt: Crawl-delay: 40`; `*: Allow: /` | kein Abstand | **Host ruht** | ruht | ruht | ruht |
| g) `USER-AGENT: ALT` mit `Disallow: /` | erlaubt | **abgelehnt** | abgelehnt | abgelehnt | abgelehnt |
| h) nur `*: Disallow: /api` | abgelehnt (star) | abgelehnt (star) | abgelehnt | abgelehnt | abgelehnt |

Die Antworten: **(1)** wie oben. **(2)** jedes Token für sich nach RFC 9309, mit eigenem Rückfall auf `*`; erlaubt ist,
was alle erlauben. Am strengsten, aber ein `Allow` für das alte Token geht verloren (d). **(3)** Vorrang: aktuelles Token,
dann die früheren in der Reihenfolge der Liste, dann `*`. Regeln für das alte Token gelten nur, solange es für das neue
keine Gruppe gibt (b, c, e). **(4)** alle unsere Gruppen zu einer zusammenfassen (RFC-Kombination, längste Regel,
`Allow` bei Gleichstand): ein `Allow` für das neue Token hebt ein gleich langes `Disallow` für das alte auf (c).

**Bau (nur `gateway`):** `RobotsRules.parse(content, product, former=())` sammelt die Gruppen je Token; `RobotsRules`
hält statt einer Regelliste je Token mit Gruppe eine Liste mit Art (`product`, `former`) oder eine für `*`. `allows`
verlangt alle, `deciding` gibt die ablehnende Regel des ersten ablehnenden Tokens (aktuelles zuerst) mit seiner Art.
`group` wird `product`, `former`, `star` oder `none`: die Art, die abgelehnt hat, sonst die der ersten geltenden Gruppe.
`_fetch_robots` übergibt `self._policy.former_tokens`.

### 2.3 Fingerabdruck und gespeicherte Erinnerungen (F3)

Mit F2 = 1 kann eine längere Liste eine Ablehnung aufheben (Beispiel d: vorher `*`, jetzt die erlaubende Gruppe für
`Alt`). `earthx_display_robots` hielte die Ablehnung, bis sich die Datei ändert, weil der Fingerabdruck heute nur den
Inhalt abdeckt [P]. Eine strengere Antwort (a–c, e–g) braucht nichts: Der Host wird ohnehin geprüft und dabei abgelehnt.

**Empfehlung (F3 = 1):** `robots_fingerprint` = SHA-256 über die geltende Tokenliste (aktuell und früher, klein
geschrieben, sortiert, eine Zeile) und den Inhalt. Ändert sich die Liste, weicht jeder gemerkte Fingerabdruck einmal ab;
`display_run` prüft diese Hosts im nächsten Lauf erneut (eine Anfrage an `robots.txt` je Host, dann die Prüfung des
Blocks wie bei einer geänderten Datei). Keine Migration, keine Änderung in `display_checks` oder `display_run`; der
Fingerabdruck bleibt 64 Hex-Zeichen. Auf dem Server ist die Tabelle vor dem ersten Harvest leer; lokal betrifft es
Ottos Datenbank einmal nach dem Merge.

Andere Wege: (2) Fingerabdruck unverändert; eine aufgehobene Ablehnung (d) bleibt, bis der Betreiber die Datei ändert.
(3) Eine Migration leert `earthx_display_robots` einmal; spätere Änderungen der Liste blieben unbemerkt.

Harvest, Register, Linkprüfung, Kartenbilder und Vektordateien merken sich keine Ablehnung über den Lauf hinaus [P];
für sie gilt die neue Antwort ab dem nächsten Lesen der `robots.txt` (höchstens 24 h, je `Gateway`-Objekt).

### 2.4 Ausnahmen (F4)

**Empfehlung (F4 = 1): unverändert.** `Policy.robots_waived` greift nach der Prüfung für jede Ablehnung im Pfad der
Ausnahme, gleich ob sie aus der Gruppe des aktuellen, eines früheren Tokens oder `*` kommt; der `Crawl-delay` gilt
weiter, jetzt der größte aus allen geltenden Gruppen. `robots_exception` in den Quell-Dateien, `robots_exceptions` der
`Policy` und `_robots_line` bleiben, wie sie sind.

Anderer Weg (2): Die Ausnahme gilt nicht für eine Ablehnung aus der Gruppe eines früheren Tokens. Dagegen spricht: Die
Ausnahme ist für dokumentierte Metadaten-APIs gedacht, die der Betreiber selbst als Weg nennt; welche Gruppe den Pfad
sperrt, ändert daran nichts.

### 2.5 Log, Bericht und Seite (F5)

- **Log:** `RobotsDisallowed.rule` nennt `group:former`, wenn die Gruppe eines früheren Tokens abgelehnt hat, sonst wie
  heute `group:product` oder `group:star`. Kein Token und kein Pfad im Log, wie bisher. Keine neue Log-Zeile beim Start.
- **Bericht des Harvest** (`_robots_line`): unverändert.
- **Seite `/about/crawler`** (Englisch), Abschnitt „robots.txt“, statt „We match groups against the token X, else `*`“:
  „We match groups against our token `<Token>` and the tokens we used before: `<früher>`. When groups name several of
  them, we follow the strictest of their answers and the longest `Crawl-delay`; `*` applies only when no group names
  one of them.“ Ohne frühere Tokens entfällt der Teil zu ihnen.
  - **Empfehlung (F5 = 1):** Die Seite nennt die früheren Tokens: die aus `EARTHX_CRAWLER_AGENT_FORMER` (der Proxy
    bekommt die Variable; Caddy teilt sie bei jedem Abruf, jeder Wert durch `| html`) und das Token der lokalen Vorgabe
    als fester Text mit `data-from="robots.default_token"`, den der Seitentest gegen `product_token(DEFAULT_USER_AGENT)`
    prüft. Kein Name des Servers im Repo.
  - Anderer Weg (2): Die Seite sagt nur „and the tokens we used before“, ohne Namen; der Proxy braucht die Variable
    nicht.
  - Unter „How to limit or block us“ bleibt die Beispielzeile mit dem aktuellen Token.

### 2.6 Konfiguration des Servers

| Stelle | Änderung |
|---|---|
| `compose.prod.yaml` | `EARTHX_CRAWLER_AGENT_FORMER: ${EARTHX_CRAWLER_AGENT_FORMER:-}` in `x-db-env` und `x-measure` (dieselben Dienste wie `EARTHX_USER_AGENT`) und im Dienst `proxy` (F5 = 1) |
| `docker-compose.yml` | dieselbe Zeile neben jedem `EARTHX_USER_AGENT: ${EARTHX_USER_AGENT:-}` |
| `.env.prod.example` | `EARTHX_CRAWLER_AGENT_FORMER=` mit Kommentar: Tokens, unter denen die Plattform früher abgerufen hat; beim Wechsel das bisherige `EARTHX_CRAWLER_AGENT` hier anhängen; das Token der lokalen Vorgabe zählt von selbst |
| `deploy/check-secrets.sh` | in `OPTIONAL_SETTINGS` (leer: `ok … empty, off`); sonst Form je Token wie §2.1, Höchstzahl, Doppelte, nicht gleich `EARTHX_CRAWLER_AGENT`; Meldungen ohne Wert |
| `backend/tests/test_release_workflow.py` | **keine Änderung:** prüft Images, Secret-Dateien und die Schritte des Workflows, keine Einstellungen von `compose.env` |
| `.github/workflows/ci.yml` (Platzhalter) | **keine Änderung:** der Schritt „Production overlay resolves“ braucht nur Platzhalter für `${…:?}`; die neue Variable hat `:-` und ist optional. Der Abgleich in `test_compose_prod.py` bleibt grün |
| `deploy/proxy/compose.check.yaml`, `check.sh`, `Caddyfile` (Kommentarzeile 8) | Variable für die Prüfung der Seite; `check.sh` rendert mit zwei früheren Tokens und, für die Maskierung, mit einem Wert voller `<`, `>`, `"` und `&` (Caddy prüft keine Form) |
| Secrets | keine |

### 2.7 Handbuch

- `docs/betrieb.md` §11 „Token nicht still ändern“: neuer Ablauf beim Wechsel — bisheriges `EARTHX_CRAWLER_AGENT` an
  `EARTHX_CRAWLER_AGENT_FORMER` anhängen, neues Token setzen, `check-secrets.sh`, Deploy; ein früheres Token nie
  entfernen, solange Betreiber es nutzen könnten (keine Frist, nicht entschieden).
- `docs/betrieb.md` §10.2 N1: Hinweis auf die Variable (für den ersten Wechsel leer lassen, wenn F1 = 1).
- `docs/go-live.md` V3: Verweis auf M6-32 statt „das Token danach nie ohne Übergang ändern“ allein.
- `docs/plans/m6/m6-11-ausgehende-ip.md` §9: beide Zeilen als gebaut markieren.
- `docs/ENTSCHEIDUNGSLOG.md`: eine Zeile mit den Antworten, eine mit dem Bau.

### 2.8 Dateien und Umfang [A]

`gateway`: `policy.py` (Feld, Leser, Prüfung), `robots.py` (Gruppen je Token), `client.py` (Aufruf, Fingerabdruck);
Konfiguration und Seite wie §2.6; Doku wie §2.7. Kein anderes Modul ändert seinen Code; keine Importregel ändert sich,
kein neuer Import. Schätzung: rund 130 Zeilen Code, 80 Zeilen Konfiguration und Seite, 250 Zeilen Tests, 40 Zeilen Doku.

**Empfehlung (F6 = 1):** ein PR. Liegen Code und Tests über dem Richtwert, sage ich es im PR-Text; (2) zwei PRs:
erst `gateway` mit Tests (wirkt ohne Variable schon für das Token der lokalen Vorgabe), dann Konfiguration, Seite und
Doku.

## 3. Nicht in dieser Aufgabe

- Eine Frist, nach der ein früheres Token aus der Liste darf.
- Präfix-Abgleich von Tokens (manche Crawler werten `User-agent: Neu-Bot` auch für `Neu`); RFC 9309 verlangt Gleichheit,
  `gateway` bleibt dabei.
- Wege ohne `robots.txt` (Dateiprüfung, Health-Check, Kacheln, Suche, Aufträge, Ortssuche): unverändert.
- Umstellung der Oberfläche auf den Anzeigenamen (eigene Aufgabe laut M6-11 §7f).

## 4. Tests (beim Bau)

Alle mit synthetischen `robots.txt` und Tokens (`Neu`, `Alt`, …), ohne Netz; HTTP über die Attrappen der bestehenden
Tests in `tests/earthx/gateway`.

| Datei | Fälle |
|---|---|
| `test_robots.py` | Gruppe nur für das alte Token (a, f); für beide (b, c, e); `*` gilt nicht, wenn eines unserer Tokens eine Gruppe hat (d), gilt ohne (h); Groß- und Kleinschreibung in `robots.txt` und in der Liste (g); leere Liste = heutiges Verhalten (die bestehenden Fälle unverändert und ein Vergleich über alle Beispiele); mehrere Gruppen eines früheren Tokens werden zusammengefasst; `group` = `former` nur, wenn eine frühere Gruppe ablehnt; ein Token, das nur als Teil eines anderen vorkommt (`Alte`), passt nicht |
| `test_policy.py` bzw. `test_user_agent.py` | Leser der Variablen: leer, nur Leerzeichen, ein und mehrere Tokens, Leerzeichen ums Komma; ungültig: Punkt, Ziffer, `/`, Leerzeichen im Token, `@`, `*`, leeres Element, 33 Zeichen, 9 Tokens, Doppelte (auch nur in Groß- und Kleinschreibung) — jeder Fehler nennt die Variable, nie den Wert; das aktuelle Token fällt still weg; das Token der lokalen Vorgabe ist dabei (F1 = 1), aber nicht, wenn es das aktuelle ist; `Policy` mit einer Zeichenkette statt einer Menge wird abgelehnt |
| `test_client.py` | `_fetch_robots` übergibt die Liste (Ablehnung mit `group:former`); `Crawl-delay` eines früheren Tokens über 30 s lässt den Host ruhen; Fingerabdruck gleich bei gleicher Liste, verschieden bei anderer Liste und gleicher Datei (F3 = 1); `robots_waived` greift auch bei Ablehnung durch ein früheres Token (F4 = 1) |
| `test_display_run.py` (bestehend) | ein gemerkter Host mit gleicher Datei, aber anderer Liste wird erneut geprüft |
| `test_crawler_page.py` | Variablen der Seite gleich denen des Proxys und der Prüfung; jeder Wert mit `| html`; `data-from="robots.default_token"` gleich `product_token(DEFAULT_USER_AGENT)` |
| `test_compose_prod.py` | jeder Dienst mit `EARTHX_USER_AGENT` hat auch `EARTHX_CRAWLER_AGENT_FORMER`, mit `:-`; nicht in den Pflichtwerten; der Abgleich mit `ci.yml` bleibt grün |
| `test_deploy_check_secrets.py` | leer → `ok … empty, off`; gültige Liste → `ok … form`; jede ungültige Form wie oben, Doppelte, gleich dem aktuellen Token (auch in anderer Schreibweise); keine Meldung nennt einen Wert |
| `deploy/proxy/check.sh` | Seite mit zwei früheren Tokens: beide stehen in der Regelzeile, das aktuelle steht in der Beispielzeile; ohne Variable entfällt der Satzteil |

Zweckfremde Nutzung: `*` als früheres Token würde `*` zu „unserer“ Gruppe machen und ist darum durch die Form
ausgeschlossen; eine sehr lange Liste ist durch die Höchstzahl begrenzt.

## 5. Prüfungen beim Bau

Lokal nur die betroffenen Tests, nacheinander, Pfade sortiert, mit `backend/tests/test_deploy_setup.py`, weil Dateien
unter `deploy/` sich ändern; dazu `ruff check backend`, `lint-imports --config .importlinter`, `shellcheck` für
`check-secrets.sh` und `check.sh`, und `docker compose -f deploy/proxy/compose.check.yaml run --rm --no-deps check`. Die
volle Suite prüft die CI. Der Prüflauf für Otto (Caddy-Seite) kommt als `local-check`-Block mit dem Bau-PR.

## 6. Fragen an Otto

**F1 — Woher kommen die früheren Tokens?**
1. Optionale Variable `EARTHX_CRAWLER_AGENT_FORMER` (Komma-Liste, Form wie `EARTHX_CRAWLER_AGENT`, nur in
   `compose.env`) **und** automatisch das Token der lokalen Vorgabe aus dem Code (schon öffentlich) **(Empfehlung)**
2. Nur die Variable; das Token der lokalen Läufe trägst du bei N1 selbst ein
3. Datei im Repo
4. Feste Liste im Code

**F2 — Wie wirken die Gruppen zusammen (Beispiele §2.2)?**
1. Gruppen unserer Tokens vor `*`; darunter die strengste Antwort je Token; `Crawl-delay` der größte **(Empfehlung)**
2. Jedes Token für sich mit eigenem Rückfall auf `*`, die strengste Antwort (ein `Allow` für das alte Token gegen ein
   `Disallow` für `*` geht verloren)
3. Vorrang aktuelles Token → frühere → `*`
4. Alle unsere Gruppen zu einer zusammenfassen (längste Regel, `Allow` bei Gleichstand)

**F3 — Gespeicherte Ablehnungen (`earthx_display_robots`)?**
1. Fingerabdruck über Tokenliste und Datei; nach einer Änderung der Liste wird jeder gemerkte Host einmal neu geprüft
   **(Empfehlung)**
2. Fingerabdruck unverändert lassen
3. Einmal per Migration leeren

**F4 — Ausnahmen (`robots_waived`, `robots_exception`)?**
1. Unverändert, auch gegen Ablehnungen aus Gruppen früherer Tokens **(Empfehlung)**
2. Nicht gegen Ablehnungen aus Gruppen früherer Tokens

**F5 — Was nennt die Seite `/about/crawler`?**
1. Die früheren Tokens mit Namen (Variable über den Proxy, Token der lokalen Vorgabe als geprüfter fester Text); Log nur
   `group:former` **(Empfehlung)**
2. Nur „and the tokens we used before“, ohne Namen; Log wie 1

**F6 — Wie viele Bau-PRs?**
1. Einer **(Empfehlung)**
2. Zwei: erst `gateway` mit Tests, dann Konfiguration, Seite und Doku

## 6a. Antworten Otto (18.12.2026)

F1 = 1, F2 = 1, F3 = 1, F4 = 1, F5 = 1, F6 = 1: alle Empfehlungen. Bau in einem PR, hier in #579 mit dem Plan.

## 6b. Bau und Abweichungen

- **`gateway`:** `Policy.former_tokens` (Vorgabe aus `EARTHX_CRAWLER_AGENT_FORMER`, Leser `former_tokens_from_env`,
  Prüfung `check_crawler_token`). Das Token der lokalen Vorgabe kommt in `__post_init__` dazu, das aktuelle Token fällt
  dort weg. `RobotsRules` hält je Token mit Gruppe einen Regelsatz (`rulesets`), dazu `refusal(path)` mit der Art der
  ablehnenden Gruppe; `group` ist jetzt eine abgeleitete Eigenschaft. `robots.robots_fingerprint(content, tokens)` und
  `client._fetch_robots` übergeben die Liste; `_check_robots` meldet `group:<art>` der ablehnenden Gruppe.
- **Abweichung 1:** Eine zweite Schreibweise desselben Tokens lehnt die Variable ab; eine `Policy`, der ein Aufrufer die
  Liste direkt gibt, lässt sie still weg. So bricht kein Test oder Aufrufer an einer Doppelung, der Server aber schon
  beim Start. Die Höchstzahl 8 gilt in beiden.
- **Abweichung 2:** Kein neuer Test in `display_run`: Der Schritt vergleicht nur Fingerabdrücke als Text, und der
  bestehende Test in `tests/integration/test_display_run_maps.py` deckt „anderer Fingerabdruck → neu prüfen“ ab. Neu
  ist nur, dass sich der Fingerabdruck mit der Liste ändert; das prüft `test_robots.py`
  (`test_the_fingerprint_changes_with_the_list_not_with_its_spelling`).
- **Abweichung 3:** In `check-secrets.sh` und in der Vorlage der Seite heißen die Schleifenvariablen `agent`, nicht
  `token`: Der Scanner in `test_deploy_setup.py` liest `token=` und `token :=` als Secret.
- **Aus dem Review (Subagent `reviewer`):** (a) Bei 8 Tokens in der Variablen hielt die fertige `Policy` mit dem Token
  der lokalen Vorgabe 9, und `dataclasses.replace` (Weiterleitung einer `robots.txt`, Rasterkopie, Proben) brach an der
  Höchstzahl ab. Jetzt zählt die Höchstzahl ohne dieses Token; Test mit `replace`. (b) `gateway` entfernt um ein Komma
  nur Leerzeichen wie `check-secrets.sh`, ein Tab ist in beiden ungültig. (c) `check-secrets.sh` lehnt das Token der
  lokalen Läufe in der Liste ab (es zählt von selbst und stünde sonst doppelt auf der Seite); ein Test hält den Text im
  Skript gleich `product_token(DEFAULT_USER_AGENT)`. Bleibt: Ist das aktuelle Token selbst das der lokalen Vorgabe
  (nur lokal, die Seite läuft nur auf dem Server), nennte die Seite es auch als früheres.
- **Seite:** Caddy setzt die früheren Tokens je auf eine eigene Zeile; `check.sh` prüft sie zeilenweise. Ein leeres
  Element der Liste fügt nichts ein.
- **Umfang** (`git diff --numstat` ohne Plan): Code rund 200 Zeilen (`gateway` 150, Konfiguration und Seite 70), Tests
  rund 260, Doku rund 10; zusammen etwa 490, über dem Richtwert, vor allem durch die Tests der Fehlerfälle.

## 7. Log-Zeilen

Zwei Zeilen in `docs/ENTSCHEIDUNGSLOG.md` vom 18.12.2026: die Antworten und der Bau.

## 8. Prüfungen in der Sitzung (Fassung 2, gebaut)

Nacheinander, nie zwei Läufe gleichzeitig:

| Lauf | Ergebnis |
|---|---|
| `pytest backend/tests/compose backend/tests/earthx/discovery backend/tests/earthx/gateway backend/tests/earthx/readers backend/tests/integration/test_display_run_maps.py backend/tests/test_deploy_check_secrets.py backend/tests/test_deploy_setup.py backend/tests/test_module_boundaries.py` | 4248 passed, 2 skipped (nach dem Review) |
| `ruff check backend` | ohne Befund |
| `lint-imports --config .importlinter` (mit `PYTHONPATH=backend`) | 19 kept, 0 broken |
| `shellcheck` 0.9.0: `check-secrets.sh` | ohne Befund; `check.sh` nur die drei Hinweise SC2016, die schon auf `main` stehen |
| `docker compose -f deploy/proxy/compose.check.yaml run --rm --no-deps check` (Caddy 2.11.9, gepinnt) | 121 × `ok`, `alles ok` (nach dem Merge von `main` mit M6-34; vorher 111); neu: `Seite: fruehere Tokens genannt und maskiert` |
| `docker compose -f docker-compose.yml -f compose.prod.yaml config` mit den Platzhaltern der CI und `EARTHX_CRAWLER_AGENT_FORMER=Alt` | löst auf; die Variable steht in 14 Diensten |

Die volle Suite prüft die CI.

**Prüflauf für Otto** (die Seite mit Caddy gegen Stand-ins, ohne Domain, Server und Stack; wie `m6-11-proxy`):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 579 -Name m6-32-proxy
```

<!-- local-check:m6-32-proxy -->
```powershell
# M6-32: Caddyfile und Infoseite des Branches mit Caddy gegen Stand-ins, mit zwei frueheren Tokens.
$previous = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$lines = & docker compose -f deploy/proxy/compose.check.yaml run --rm --no-deps check 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE
$ErrorActionPreference = $previous
$lines | Set-Content -Path (Join-Path $out 'proxy-check.txt') -Encoding UTF8
$lines | Where-Object { $_ -match '^(ok|FEHLER) ' -or $_ -match '^alles ok|Abweichung' } | ForEach-Object { Write-Host $_ }
if ($code -ne 0) { throw "Pruefung des Proxys mit Exit $code; Einzelheiten in proxy-check.txt" }
```
<!-- /local-check -->

Erwartet: 121 Zeilen `ok`, darunter elf `Seite: …` (neu: `Seite: fruehere Tokens genannt und maskiert`) und acht
`/about/crawler …`, zuletzt `alles ok`. Die Ausgabe in `..\earthx-ausgaben\579-m6-32-proxy\proxy-check.txt` enthält
keine Adressen.
