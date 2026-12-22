# M6-11 — Ausgehende IP und Höflichkeit

**Stand:** 02.12.2026, **Fassung 3, fertig.** Antworten Otto auf Q1–Q7 in §7a, auf Q8 und Q9 in §7c; Prüfung der Hosts mit Grenze 1 in §7d; CI und Merge von `main` in §7e; Anzeigename und Crawler-Token getrennt in §7f (spätere Aufgabe, [#502](https://github.com/oscipal/earthX/pull/502); wo §0–§6 vom „Namen“ als Token sprechen, gilt §7f). **Aufgabe:** M6-11 laut `docs/plans/m6/m6-server-und-konten.md` §5. **Stufe B**, Draft-PR [#494](https://github.com/oscipal/earthX/pull/494).

**Grundlage:** M6-Plan §4.6, §5 (M6-11), §9.1 Punkt 9, §11 (O4); `adr/0042` §7.2, §7.3 (F11 = 1); `adr/0033` §14 („Kontaktweg für Anbieter“); `docs/plans/m6/m6-04-proxy-tls.md` §8 (Übergabe „`/about/crawler`“); `docs/plans/m6/m6-05-server-einrichten.md` §3.4, §5.3, §6.3; `deploy/proxy/`; `backend/tests/compose/test_proxy.py`; `deploy/setup.sh`; `deploy/firewall/`; `deploy/release.sh` (nur gelesen); `docs/betrieb.md`; `compose.prod.yaml`; `docker-compose.yml`; `backend/earthx/gateway/` (`policy.py`, `client.py`, `gdal.py`); `backend/catalog/hosts.yaml`; `docs/lokale-pruefung.md`.

**Im PR:** dieser Plan; `deploy/proxy/about/crawler.html` (neu), `deploy/proxy/Caddyfile`, `check.sh`, `compose.check.yaml`; `compose.prod.yaml`; `.env.prod.example`; `deploy/check-secrets.sh`; `deploy/setup.sh` (Q7); eine Zeile in `deploy/release.sh` (Q8, Erlaubnis Otto); Tests `backend/tests/compose/test_crawler_page.py` (neu), `test_proxy.py`, `test_compose_prod.py`, `backend/tests/test_deploy_check_secrets.py`, `test_deploy_setup.py`, `test_deploy_release.py`; `docs/betrieb.md` §10.2, §11; Nachtrag `adr/0042` §7.3; eine Zeile im Entscheidungslog.
**Unverändert:** `backend/earthx/` (auch `gateway`), `frontend/` (auch `vite.config.ts`), `.github/`, `.claude/`, `CLAUDE.md`, `deploy/backup/`, `deploy/monitoring/`, `deploy/release.sh` bis auf die eine Zeile, `docker-compose.yml`. Kein Konto, keine Bestellung, keine Quelle abgerufen (`adr/0002`); keine Adresse, kein Hostname, keine Domain, keine Mail-Adresse im Repo.

Belegstufen wie in `adr/0042`: **M** in dieser Sitzung gemessen, **P** im Repo gelesen, **S** Doku bzw. Vorwissen, aus der Sitzung nicht geprüft, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Infoseite `/about/crawler`** (Englisch), vom Proxy bei jedem Abruf aus einem Template gerendert: Name, Domain, Kontakt und Name des Servers aus Variablen, die Tabelle je Host aus `hosts.yaml` des ausgerollten Commits. Jeder Wert läuft ausdrücklich durch `html`; `check.sh` beweist es mit einer `hosts.yaml` voller `<`, `>`, `"`, `'` und `&` [M]. Jede Zahl im Text ist per Test mit dem Code abgeglichen, ebenso die Liste der Schritte, die `robots.txt` lesen.
2. **User-Agent in Produktion:** `<Name>/<Commit> (+https://<Domain>/about/crawler)` für jeden Dienst, der ihn liest; `dev` ohne Release. `gateway` bleibt unverändert und setzt den Wert schon auf jede Anfrage und für GDAL [P]. `release.sh` setzt den Commit beim Tausch der Dauerdienste (Q8 = 1).
3. **Proxy:** Route `/about/crawler`, offen auch während der Sperre (Q5 = 1). Der Gleichlauf-Test mit `vite.config.ts` bleibt so streng wie vorher; statische Seiten stehen in einer geschlossenen Liste und dürfen nur ihre eine Datei ausliefern.
4. **Handbuch** (`docs/betrieb.md` §11): eine Ausgangsadresse, keine Rotation, keine zweite Adresse; IPv4 bevorzugt, auch auf dem Rechner (`/etc/gai.conf`, Q7 = 1). **Go-Live** §10.2 N1–N10: Name fest, Funktionsadresse, eigener Name des Servers mit `A`/`AAAA` (vor §10 Schritt 4), Antwort O4, PTR, Prüfbefehl (vor dem ersten Deploy), Seite, User-Agent, Sperre privater Netze aus den Diensten (Abnahme 9.1 Punkt 9).
5. **Befund für die Reihenfolge:** Der Takt des `harvester` ruft ab dem ersten Deploy Quellen ab. „Vor dem ersten Harvest vom Server“ heißt darum „vor dem ersten Deploy“ (Name, O4, Reverse-DNS).

## 1. Umfang

| Teil | Datei | Stand |
|---|---|---|
| Infoseite | `deploy/proxy/about/crawler.html` | gebaut, mit Caddy geprüft (§5) |
| Route, Ausnahme von der Sperre, Mounts | `deploy/proxy/Caddyfile`, `compose.prod.yaml` | gebaut |
| User-Agent | `compose.prod.yaml`, eine Zeile in `deploy/release.sh` | gebaut (Q8 = 1) |
| Pflichtwerte und ihre Form | `.env.prod.example`, `deploy/check-secrets.sh` | gebaut |
| Gleichlauf-Test, Seitentest | `test_proxy.py`, `test_crawler_page.py` | gebaut |
| Sperre privater Netze für alle Dienste | `test_compose_prod.py`; Go-Live N9 | gebaut |
| IPv4 bevorzugt auf dem Rechner | `deploy/setup.sh` Schritt 5 | gebaut |
| Handbuch, Go-Live | `docs/betrieb.md` §10.2, §11 | geschrieben |
| Antwort O4, Funktionsadresse, DNS, PTR | — | Otto, Go-Live N1–N7 |

## 2. Befund [P]

| Stelle | Stand | Folge |
|---|---|---|
| `gateway/client.py` | setzt `User-Agent` aus `Policy.user_agent` auf jede Anfrage; ein Aufrufer kann ihn nicht überschreiben (`adr/0025` F9); Test `tests/earthx/gateway/test_user_agent.py` | nichts zu ändern |
| `gateway/gdal.py` | `GDAL_HTTP_USERAGENT` = derselbe Wert | Lesen über GDAL trägt ihn auch |
| `gateway/policy.py` | `EARTHX_USER_AGENT`, lokal die Vorgabe `EarthX/0.1 (+https://github.com/oscipal/earthX)`; höchstens 256 Zeichen, druckbares ASCII, kein `@`; jeder Prozess prüft ihn beim Start | Mail-Adresse nur auf der Seite |
| `product_token` | `robots.txt`-Gruppen werden gegen den Text vor dem ersten `/` oder Leerzeichen abgeglichen | der Name ist das Token der Betreiber (Q1) |
| HTTP-Clients | nur `gateway` importiert `httpx`; kein anderer Client in `backend/earthx` | alle Anfragen an Quellen über `gateway`; der eigene Objektspeicher ist die Ausnahme (B8) und Caddys ACME-Anfragen gehen an Let's Encrypt, beide sind keine Quellen |
| `compose.prod.yaml` vor diesem PR | setzte `EARTHX_USER_AGENT` nicht | der Server wäre mit der lokalen Vorgabe hinausgegangen |
| Politik je Aufrufer | `robots.txt` lesen: Harvest (`harvest.source_policy`), Register (`registers.root_policy`), Linkprüfung (`linkcheck.link_policy`), Anzeige-Probe (`display_run.display_policy`), Kartenbilder (`readers.mapimage.map_image_policy`). Ohne `robots.txt`: Dateiprüfung (`propose.file_policy`, `HEAD`/`Range`), täglicher Health-Check und `materialize` (`health.policy_for`, `materialize._policy_for`), Kacheln und Suche (`api.dependencies.policy_from_registry`), Ausschnitte und Berechnungen (`api.intake`, `readers.access`), Ortssuche (`api.dependencies.build_geocoder`). Die `discovery`-Schritte teilen Plätze und Abstand über Postgres (`source_gateway`); `api` und `tiler` zählen je Prozess, ohne Abstand | die Seite sagt es so; ein Test verlangt jede Funktion, die eine `Policy` baut, auf der Seite (§3.1) |
| `harvester` mit `EARTHX_HARVESTER_SCHEDULE=on` | stündlicher Takt, Health-Check, `materialize` ab dem Start | Abrufe beginnen mit dem ersten Deploy (§0 Punkt 5) |
| `hosts.yaml` | 12 Hosts; `reason` nennt interne Verweise und einen Personennamen | auf der Seite nur Host, Verbindungen, Abstand, Zeitlimit |
| Netze | nur `proxy` am IPv6-Netz `edge`; alle anderen nur IPv4 | Anfragen an Quellen gehen über die IPv4 des Servers hinaus [A] |
| `DOCKER-USER` | sperrt private Netze für Pakete aus `docker0` und `br-+` (M6-05) | ein Dienst mit `network_mode: host` oder eigener Brücke umginge sie; jetzt per Test ausgeschlossen |
| `release.sh` | checkt den Release im Betriebsklon aus (`activate`: `git checkout --detach` vor `dc up`), Compose läuft mit `--project-directory "$CHECKOUT"`; `test_deploy_release.py` prüft `HEAD` nach Deploy, Fehler und Rückweg. Seine Compose-Aufrufe lesen nur `compose.env`, die Images kommen über die Umgebung; `EARTHX_RELEASE_COMMIT` steht nur in `current.env` | Bedingung (b) aus Q4 erfüllt (§3.3); Commit im User-Agent: Q8 = 1 (§7c) |
| Sofortsperre eines Hosts | gibt es nicht; `blocked.yaml` blendet Einträge aus, sperrt keine Abrufe | Folge §9 |

## 3. Umsetzung

### 3.1 Die Seite

`deploy/proxy/about/crawler.html`, ein Template von Caddy (Go `text/template`, **escapt nichts von selbst** [M, Gegenprobe §5]). Abschnitte: wer wir sind und wie man uns erkennt (User-Agent, Token, feste IPv4 mit Reverse-DNS auf den Namen des Servers, keine Rotation); was wir abrufen und wozu (zehn Punkte, je mit den Funktionen im Code, die ihre `Policy` bauen); Grenzen je Host (Tabelle) und Vorgaben für Hosts ohne Eintrag; `robots.txt` nach RFC 9309 (Token, `Crawl-delay`, 4xx außer 421/429 erlaubt, 421/429/5xx/unerreichbar: nichts für den Lauf, 24 h Cache, Ausnahme für dokumentierte Metadaten-APIs); `429` und `Retry-After`; wie man begrenzt oder sperrt; Kontakt (nur `EARTHX_CONTACT`).

**Woher die Werte kommen:**

| Wert | Quelle | Prüfung |
|---|---|---|
| Name, Domain, Kontakt, Name des Servers | Umgebung des Proxys (`{{ env … }}`) aus `compose.env` | Test: Variablen der Seite = Variablen des Dienstes und der Prüfung |
| Tabelle je Host | `readFile "catalog/hosts.yaml"` → `splitFrontMatter`, bei jedem Abruf | `check.sh`: eine Zeile je Host; Test: nur `connections`, `interval_s`, `timeout_s`, nie `reason` |
| Zahlen im Text | `<span data-from="…">` | Test: gleich den Konstanten bzw. den gebauten `Policy`-Objekten (`MAX_CRAWL_DELAY_S`, `ROBOTS_MAX_AGE_S`, `BACKOFF_*`, `MAX_ATTEMPTS`, `MAX_RETRY_AFTER_S`, Vorgaben der Politiken); jede andere Zahl im Text ist ein Fehler (außer 9309 und 429) |
| Abrufwege und `robots.txt` | `data-robots`/`data-no-robots` | Test: jede Funktion in `backend/earthx`, die eine `Policy` baut (AST), steht auf der Seite, unter `data-robots` genau die mit `obey_robots=True`; einzige Ausnahme `gateway.policy.policy_from_env` (kein Prozess nutzt sie) |

**Maskierung (Q4 Bedingung a):** jede ausgebende Aktion endet auf `| html`; ein Test findet jede ohne (Gegenproben mit vier Formen). `check.sh` rendert danach eine `hosts.yaml`, deren Host, Verbindungen, Abstand und Zeitlimit `<script>"&x`, `<b>&"`, `</td>&'` und `<i>` sind, und verlangt die maskierte Zeile ohne jedes Markup; ebenso Kontakt und Name des Servers mit `"`, `'`, `<`, `>` und `&` aus der Umgebung.

### 3.2 User-Agent

```yaml
x-user-agent: &user-agent ${EARTHX_PUBLIC_NAME:?…}/${EARTHX_RELEASE_COMMIT:-dev} (+https://${EARTHX_DOMAIN:?…}/about/crawler)
```

über die Postgres-Einstellungen (`x-db-env`, alle Dienste mit Datenbank) und die Messdienste (`x-measure`). Test: jeder Dienst, der `EARTHX_USER_AGENT` in `docker-compose.yml` liest, bekommt genau diesen Wert; mit Beispielwerten besteht er `check_user_agent`, und `product_token` ist der Name. `check-secrets.sh` prüft die Form des Namens (Buchstabe, dann bis zu 31 aus `A-Z a-z 0-9 . _ -`). `EARTHX_RELEASE_COMMIT:-dev` ist der einzige Wert mit Vorgabe in `compose.prod.yaml` (Q2: „ohne Release ein fester Wert wie dev“); der Test der Pflichtwerte nennt ihn als Ausnahme.

### 3.3 Proxy

```text
@locked not path /health /about/crawler
handle /about/crawler {
	root * /var/www
	rewrite * /about/crawler.html
	templates
	header Content-Type "text/html; charset=utf-8"
	header Cache-Control "no-cache"
	file_server
}
```

Mounts: `./deploy/proxy/about:/var/www/about:ro`, `./backend/catalog:/var/www/catalog:ro`. **Bedingung (b) aus Q4:** Die Pfade gelten relativ zum Projektverzeichnis; `release.sh` ruft Compose mit `--project-directory "$CHECKOUT"` (Betriebsklon) auf und checkt dort den Release aus, bevor es die Dienste tauscht (§2; ein Test liest beides aus `release.sh`). Beim Rückweg und nach einem Fehler checkt es den vorigen Commit aus. Gemessen [M]: Caddy mit Verzeichnis-Mounts eines Git-Klons zeigt nach `git checkout` eines anderen Commits ohne Neustart sofort dessen `hosts.yaml` (1 → 2 → 1 Zeilen). Zwischen Checkout und Tausch (Minuten) zeigt die Seite schon den neuen Stand; das ist hinnehmbar.

**Gleichlauf-Test** (`test_proxy.py`): Die Pfade von `@api`/`@tiler` sind weiter genau die Schlüssel von Vite. Neu ist `STATIC_PAGES` als geschlossene Liste; die `handle`-Blöcke sind genau `/health`, die statischen Seiten, `@api`, `@tiler`, Frontend. Der Block einer Seite besteht genau aus `root * /var/www`, einem `rewrite` auf eine Datei, `templates`, den zwei Kopfzeilen und `file_server`; die Datei liegt im Repo; der Pfad liegt unter keiner Route von Vite, `@api`, `@tiler` oder `/health`. Gegenproben: `reverse_proxy` statt `file_server`, `rewrite` auf ein Muster, `root * /`, ein nicht gelisteter `handle`, Pfade unter `/stac`, `/datasets`, `/health`, `/results`: je rot.

### 3.4 Pflichtwerte

`.env.prod.example` und `check-secrets.sh`: `EARTHX_PUBLIC_NAME`, `EARTHX_CONTACT` (eine Mail-Adresse), `EARTHX_SERVER_NAME` (klein geschrieben, unter `EARTHX_DOMAIN`, nicht die Domain selbst, Q6 = 2). Ausgegeben wird nie ein Wert. Neun neue Fälle im Test.

### 3.5 Rechner und Handbuch

- `setup.sh` Schritt 5 schreibt `/etc/gai.conf` (Vorgabetabelle von glibc nach RFC 3484, `::ffff:0:0/96` mit 100 zuerst); ganz, weil eine einzige Zeile die Vorgabe von glibc ersetzt [S, `gai.conf(5)`]. Kein neuer Schritt, damit die Nummern von M6-08/M6-09 nicht kollidieren.
- `docs/betrieb.md` §11 (Regeln) und §10.2 (Go-Live N1–N10, Präfix N gegen Kollisionen mit den Schrittnummern anderer Aufgaben). N1–N3 vor §10 Schritt 4, weil die Werte in `compose.env` und das Notfallpaket gehören; N4–N6 vor dem ersten Deploy. Prüfbefehle geben weder Adresse noch Namen aus; die Adressen für `A`/`AAAA` und PTR liest Otto nur am eigenen Bildschirm.

### 3.6 Sperre privater Netze für alle Dienste

- Test: kein Dienst aus Basis oder Überlagerung mit `network_mode` außer `none`; alle Netze Treiber `bridge`, ohne eigenen Brückennamen, nicht extern.
- Go-Live N9 (Abnahme 9.1 Punkt 9): aus `api`, `tiler`, `worker`, `harvester`, einem Einmal-Lauf mit dem Image des Release im Projektnetz und dem Proxy je `10.0.0.1` und `169.254.169.254`, aus dem Proxy auch `fc00::1`; zählt nur mit steigendem Zähler von `EARTHX-BLOCKED` (wie M6-05 §5.3). 13 Zeilen `ok` erwartet.

## 4. Tests und Prüfungen in der Sitzung

Nacheinander, nie zwei Läufe gleichzeitig:

| Lauf | Ergebnis |
|---|---|
| `pytest backend/tests/compose backend/tests/test_deploy_check_secrets.py backend/tests/test_deploy_setup.py backend/tests/earthx/gateway backend/tests/test_module_boundaries.py` | siehe PR-Text |
| `ruff check backend`, `lint-imports --config .importlinter`, shellcheck 0.9.0 für `check-secrets.sh`, `setup.sh`, `check.sh`, `docker-user.sh` | siehe PR-Text |
| `docker compose -f deploy/proxy/compose.check.yaml run --rm --no-deps check` (Caddy 2.11.9, gepinnt) | 52 × `ok`, `alles ok` (15 neue: acht `Seite: …`, sieben `/about/crawler …`) |
| Gegenprobe: `| html` an einer Spalte entfernt | `FEHLER Seite: Werte aus hosts.yaml nicht maskiert` |
| Gegenprobe: `obey_robots=False` in `link_policy`; Ortssuche von der Seite genommen | Test der Abrufwege je rot |
| Gegenprobe: User-Agent aus `x-db-env` entfernt | zehn Dienste rot |
| `docker compose … config` mit Platzhaltern | jeder Dienst mit User-Agent zeigt `<Name>/dev (+https://…/about/crawler)` |

Frontend unberührt: keine Typprüfung, kein Lint dort.

### 4a. Review vor dem PR

Ein unabhängiger Review des Diffs (Subagent `reviewer`) fand vier Fehler und fünf Hinweise; umgesetzt:

- Seite: „für alle Prozesse zusammen“ stimmte nicht (`api` und `tiler` zählen je Prozess, ohne Abstand; Q9); Text nennt jetzt, wer teilt und wo der Abstand gilt.
- Seite: der tägliche Health-Check und `materialize`, Ausschnitte und Berechnungen sowie die Ortssuche fehlten in „What we fetch“. Der Test verlangt jetzt **jede** Funktion, die eine `Policy` baut, auf der Seite, nicht nur die mit ausdrücklichem `obey_robots`.
- Handbuch: die drei Werte standen erst „vor Schritt 19“ in `compose.env`, `check-secrets.sh` (§10 Schritt 8) verlangt sie aber; jetzt N1–N3 vor §10 Schritt 4, damit sind sie auch im Notfallpaket. Woher Otto die Adressen für `A`/`AAAA` und PTR nimmt, steht jetzt dabei; N8 nennt die Folge von Q8.
- Seite: `robots.txt` mit 421 gilt wie 429 und 5xx; der Harvest ruht nach 60 min Warten bis `Retry-After` bzw. bis zum nächsten Tag (UTC). Kommentar in `setup.sh`: Tabelle nach RFC 3484 (glibc), nicht RFC 6724.

## 5. Prüflauf für Otto

Die Caddyfile und die Seite des Branches mit echtem Caddy, ohne Domain, Server und Stack (wie `m6-04-proxy`, jetzt mit den Prüfungen der Seite). Aufruf:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 494 -Name m6-11-proxy
```

<!-- local-check:m6-11-proxy -->
```powershell
# M6-11: Caddyfile und Infoseite des Branches mit Caddy gegen Stand-ins, ohne Domain, Server und Stack.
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

Erwartet: 54 Zeilen `ok`, darunter zehn `Seite: …` und sieben `/about/crawler …`, zuletzt `alles ok` (Stand §7f; vorher 52 und acht). Die Ausgabe in `..\earthx-ausgaben\494-m6-11-proxy\proxy-check.txt` enthält keine Adressen.

**Nachtrag M6-38, 22.12.2026** ([#606](https://github.com/oscipal/earthX/pull/606)): Die Tabelle der Seite hat seit `0047676cf` fünf Spalten („Harvest spacing“, `harvest_interval_s`); `check.sh` erwartete noch vier Zellen und meldete `FEHLER  Seite: Werte aus hosts.yaml nicht maskiert`. Die Zeile im Check hat jetzt fünf Zellen, auch die neue mit Zeichen, die HTML maskieren muss. `test_crawler_page.py` vergleicht in der CI die Spalten der Seite mit der `hosts.yaml` und der erwarteten Zeile des Checks; eine neue Spalte nur auf der Seite macht ihn rot. Derselbe Block, Aufruf:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 606 -Name m6-11-proxy
```

Erwartet: 121 Zeilen `ok`, darunter elf `Seite: …` (auch `Seite: Werte aus hosts.yaml maskiert`) und acht `/about/crawler …`, zuletzt `alles ok`. Die Ausgabe liegt in `..\earthx-ausgaben\606-m6-11-proxy\proxy-check.txt`.

## 6. Go-Live (für M6-13)

`docs/betrieb.md` §10.2: N1–N3 vor §10 Schritt 4, N4–N6 vor dem ersten Deploy (Schritt 19), N7–N10 danach.

## 7. Rückfragen (Fassung 1)

**Q1 — Welcher öffentliche Name steht im User-Agent (Token für `robots.txt`) und auf der Seite?**
1. Nur Variable `EARTHX_PUBLIC_NAME`, Pflichtwert ohne Vorgabe in Produktion; Otto entscheidet bis vor dem ersten Harvest vom Server und ändert ihn danach nicht mehr ohne Übergang **(Empfehlung)**
2. Jetzt „EarthX“ (wie die Vorgabe lokal).
3. Jetzt der Name zur Domain.

**Q2 — Was ist die „Fassung“ im User-Agent?**
1. Commit des laufenden Release (`EARTHX_RELEASE_COMMIT` aus `current.env`) **(Empfehlung)**
2. eine feste Nummer in `compose.env`, von Hand erhöht
3. keine Fassung

**Q3 — Kontaktweg auf der Seite?**
1. Funktionsadresse unter der Domain, Weiterleitung beim Registrar; Wert nur in `compose.env` **(Empfehlung)**
2. Issues im öffentlichen Repo
3. Formular, erst mit M6-12 oder Teil 2

**Q4 — Wie kommt die Tabelle je Host auf die Seite?**
1. Der Proxy liest `hosts.yaml` des ausgerollten Commits bei jedem Abruf (Caddy-Templates) **(Empfehlung)**
2. erzeugte HTML-Datei im Repo mit Vergleichstest
3. keine Tabelle, nur Link

**Q5 — Ist `/about/crawler` schon während der Sperre aus F6 offen?**
1. Ja, wie `/health` **(Empfehlung)**
2. Nein, erst mit M6-12

**Q6 — Worauf zeigt der Reverse-DNS?**
1. Auf die Domain selbst **(Empfehlung)**
2. Auf einen eigenen Namen mit eigenem `A`/`AAAA`

**Q7 — IPv4 bevorzugt auch für Programme des Rechners?**
1. Ja, `/etc/gai.conf` über `setup.sh` **(Empfehlung)**
2. Nein, nur Vermerk im Handbuch

## 7a. Antworten Otto (01.12.2026)

- **Q1 = 1.** Folge: Ändert sich der Name, soll die Prüfung von `robots.txt` auch Regeln für den alten Namen beachten; eigene Aufgabe, `gateway` bleibt hier unverändert (§9). Go-Live-Schritt: Name fest vor dem ersten Harvest vom Server (N1).
- **Q2 = 1;** ohne Release (lokal) ein fester Wert wie `dev`.
- **Q3 = 1.**
- **Q4 = 1** unter zwei Bedingungen: (a) jeder Wert aus `hosts.yaml` im Template ausdrücklich HTML-maskiert, Test mit `<`, `>`, `"` und `&` (§3.1); (b) Beleg, dass der Betriebsklon nach `release.sh` auf dem ausgerollten Commit steht und der Proxy genau diese Datei liest (§2, §3.3); sonst Rückfrage statt `release.sh` zu ändern.
- **Q5 = 1.**
- **Q6 = 2:** eigene Subdomain nur für den Server, Name als Variable; Grund: ein späteres CDN vor der Domain (F16) würde Reverse-DNS und Vorwärtseintrag trennen. Go-Live mit `A`/`AAAA`, PTR beim Hoster und Prüfbefehl (N3, N5, N6).
- **Q7 = 1.**

## 7b. Rückfragen aus der Umsetzung (beantwortet in §7c)

**Q8 — Wie kommt der Commit des Release in den User-Agent der Dauerdienste?** Befund (§2): `release.sh` startet `api`, `tiler`, `worker`, `harvester` mit `compose.env` und den Images aus der Umgebung, nicht mit `current.env`; `EARTHX_RELEASE_COMMIT` fehlt dort, also trügen sie `…/dev (…)`. Nur Läufe mit `dc` aus dem Handbuch (Harvest-Schritte) trügen den Commit. `release.sh` fasse ich in M6-11 nicht an.
1. Eine Zeile in `release.sh` (`use_images` exportiert auch `EARTHX_RELEASE_COMMIT`), in einem kleinen PR nach M6-08 und M6-09 oder mit deiner Erlaubnis hier; N8 prüft es **(Empfehlung)**
2. Fassung als fester Wert in `compose.env`, von Hand gepflegt (Q2 = 2)
3. Commit als Build-Argument ins App-Image (braucht `.github/workflows/release.yml`)

**Q9 — Wie viele Prozesse teilen die Grenze je Host?** Befund aus dem Review (§4a): `compose.prod.yaml` setzt `EARTHX_SOURCE_INSTANCES: "1"` in `api` **und** `tiler` (M6-03). Nach M5-36 §5.1 ist der Wert die Zahl der Prozesse `api` und `tiler` **zusammen**; mit 1 nimmt jeder die volle Grenze, zusammen also das Doppelte (z. B. 12 statt 6 Verbindungen zu einem Host mit 6). Die Seite sagt deshalb heute „each keep to it on their own“.
1. `"2"` in beiden, eine Zeile je Dienst und der Test von M6-03; jeder Prozess nimmt die Hälfte (mindestens 1). Die Seite sagt dann „together“ **(Empfehlung)**
2. so lassen; die Seite bleibt bei „each on their own“

## 7c. Antworten Otto (02.12.2026) und Umsetzung

- **Probe `m6-11-proxy`** bei Otto (Stand `eea43dd9`): alle Prüfungen `ok`, `alles ok`.
- **Q8 = 1, hier:** Erlaubnis für genau eine Änderung in `release.sh`. `activate` exportiert `EARTHX_RELEASE_COMMIT` vor dem Tausch der Dauerdienste; das gilt für Deploy, Rückweg nach einem roten Release, Rollback und die Probe. Drei Tests in `test_deploy_release.py` (die Attrappe von Docker zeichnet den Wert auf); ohne die Zeile werden sie rot. Sonst nichts an `release.sh`.
- **Q9 = 1** unter der Bedingung, zu prüfen, welche Dienste die Grenze je Host **im Prozess** teilen. Befund [P]:

| Dienst, Teil | Grenze aus `hosts.yaml` | geteilt über |
|---|---|---|
| `api` (Suche, Wolkenanteil) und `tiler` (Kacheln) | ja, `policy_from_registry` mit `EARTHX_SOURCE_INSTANCES`, Platz je Prozess (`ReadSlots`), ohne Abstand | **im Prozess** |
| `api`, Kartenbilder (`map_image_route`) | ja, mit Abstand | Postgres (M5-37) |
| `harvester` und alle Schritte von `discovery` (Harvest, Linkprüfung, Register, Anzeige-Probe, Health-Check, `materialize`) | ja, mit Abstand | Postgres (`source_gateway`) |
| `worker`, Pyramidenbau | ja, mit Abstand (sonst 0,25 s) | Postgres (`HostTurns`) |
| `worker`, Aufträge (Ausschnitte, Berechnungen; `read_access_for`) | **nein**: Vorgabe der `Policy`, 6 je Host und Auftrag | keiner (Folge §9) |
| `api`, Ortssuche | eigener Wert, 1 Verbindung | im Prozess, nur `api` |

  Damit ist die Zahl **2** (`api` und `tiler`, je ein Container). `compose.prod.yaml` setzt sie über einen Anker in beiden. Ein Test leitet sie ab: Er sucht per AST die Module, die `source_instances_from_env` aufrufen (`earthx.api.main`, `earthx.api.tiler`), dann die Dienste, deren Befehl eines davon startet, zählt deren Container (`deploy.replicas`, sonst 1) und verlangt genau diese Zahl in jedem davon und die Variable in keinem anderen Dienst. Gegenprobe: mit `"1"` zwei Tests rot. Bei einer Grenze unter 2 (heute ein Host mit 1) liest jeder der beiden mit 1, zusammen also 2; das melden `api` und `tiler` beim Start als Warnung (M5-36 §5.1).
- **Seite:** sagt jetzt, wer über den Zähler in der Datenbank teilt, dass Kartenserver und Suchdienst die Grenze unter sich aufteilen (je mindestens 1), dass Aufträge Datendateien abseits der Tabelle mit höchstens 6 Verbindungen je Host und Auftrag lesen (Zahl per Test aus dem Code) und wo der Abstand gilt; dazu der Pyramidenbau in „What we fetch“. **Die Vorlage der Seite hat sich geändert, die Caddyfile nicht;** `check.sh` in der Sitzung: 52 × `ok`, `alles ok`.

## 7d. Hosts mit Grenze 1 und Nominatim (Prüfauftrag Otto, 02.12.2026)

- **Probe `m6-11-proxy`** bei Otto (Stand `64d74b96`): alle Prüfungen `ok`, `alles ok`.
- **Grenze 1 in `hosts.yaml`:** nur `dataset.api.hub.geosphere.at` (1 Verbindung, 16 s). Er ist nur Quelle des Harvest (`backend/catalog/sources/geosphere.yaml`), kein vollständiger Eintrag. Lesen dürfen ihn nur die Schritte von `discovery`, und die teilen über Postgres (`source_gateway`). In der Allowlist von `api` und `tiler` (`policy_from_registry`) steht er nicht, gemessen in beiden Profilen [M]: 7 Hosts, GeoSphere nicht darunter. Ein Test verlangt das für jeden Host, dessen Grenze unter der Zahl der im Prozess teilenden Dienste liegt; Gegenprobe: eine Grenze 1 für einen Host der Allowlist macht ihn rot.
- **Nominatim** steht nicht in `hosts.yaml`: Die Ortssuche hat ein eigenes `gateway` mit 1 Verbindung (`api.dependencies.build_geocoder`, Ziel aus `EARTHX_GEOCODER_URL`). Nur `earthx.api.main` baut es, nur der Dienst `api` hat die Variable; `tiler` erreicht den Geocoder nicht. Vor jeder Anfrage reserviert `adapters.nominatim.geocode` einen Takt in Postgres (`catalog.geocode_cache.PostgresRateSlot`): ein Zeiger je Upstream, um je 1 s weitergeschoben, geteilt von allen `api`-Prozessen. Liegt der Takt mehr als 2 s entfernt, sendet die Anfrage nicht; ein `429` schiebt ihn um 30 s; Antworten liegen 30 Tage (leer: 1 Tag) im Cache und erreichen Nominatim nicht. Belegt durch bestehende Tests (`tests/integration/test_geocode_cache.py`, `tests/earthx/adapters/test_nominatim.py`) und einen neuen Test, dass nur `api` den Geocoder baut. In Produktion ist die Ortssuche heute aus: `EARTHX_GEOCODER_URL` steht nicht in `.env.prod.example`.
- **Keine Rückfrage nötig:** Weder ein Host mit Grenze 1 noch Nominatim wird von `api` und `tiler` beide im Prozess gelesen.
- **Nebenbefund:** `policy_from_registry` warnt beim Start von `api` und `tiler` mit `EARTHX_SOURCE_INSTANCES` = 2 für GeoSphere („together more than the cap“), obwohl beide den Host nicht erreichen: ein Fehlalarm im Log des Servers. Die Warnung zählt alle Hosts aus `hosts.yaml`, nicht nur die der Allowlist. Folge §9 (Code in `api`, nicht hier).

## 7e. CI `compose-topology` und Merge von `main` (02.12.2026)

- **Befund (Otto):** Der Schritt „Production overlay resolves (compose config)“ des Jobs `compose-topology` brach mit „required variable EARTHX_PUBLIC_NAME is missing a value“ ab: Die drei Pflichtwerte aus M6-11 hatten dort keinen Platzhalter. Die Platzhalter stehen direkt in `.github/workflows/ci.yml`.
- **Erlaubnis Otto:** In `ci.yml` nur die Platzhalter-Zeilen dieses Schritts. Ergänzt ist eine Zeile (`EARTHX_PUBLIC_NAME`, `EARTHX_CONTACT`, `EARTHX_SERVER_NAME`), sonst nichts. Der Schritt lief in der Sitzung mit derselben Skriptzeile durch (Exit 0).
- **Test:** `test_compose_prod.py` gleicht jede Pflichtvariable `${X:?…}` aus `compose.prod.yaml` mit den Platzhaltern dieses Schritts ab und verlangt umgekehrt, dass der Schritt nichts setzt, was die Überlagerung nicht liest. Gegenprobe: mit der Fassung von `ci.yml` ohne die neue Zeile nennt er genau die drei Namen.
- **Merge von `main`** (mit A4): Konflikte nur in `test_deploy_check_secrets.py` (Zeilennummer 17 statt 14 bzw. 16: ein Image mehr und drei Werte mehr) und `test_deploy_release.py` (beide Tests behalten). Der Test der Abrufwege der Seite meldete A4s neuen Weg `readers.vector_source.fetch_source` (Vektordatei im `worker` herunterladen: eine Anfrage auf einmal, 1 s Abstand, Takt über Postgres, `robots.txt`, 429 nicht wiederholt, Abbruch bei `Crawl-delay` über 1 s). Die Seite nennt ihn jetzt; beide Zahlen prüft der Test gegen `readers.vector_source`. **Die Vorlage der Seite hat sich damit geändert, die Caddyfile nicht;** `check.sh` in der Sitzung: 52 × `ok`, `alles ok`.
- **Probe `m6-11-proxy`** bei Otto (Stand `5a38edfd`): 52 × `ok`, `alles ok`, zurück auf `main`.

## 7f. Anzeigename und Crawler-Token getrennt (Auftrag Otto 02.12.2026, Stufe B, ohne eigene Plan-Datei)

- **Entscheid Otto 02.12.2026:** öffentlicher Name „Munin.earth“; Kennwort für `robots.txt` und User-Agent „MuninEarth“. Die Oberfläche wird später in einer eigenen Aufgabe umgestellt; intern bleibt earthX. Diese beiden Namen stehen nur hier und in der Zeile des Entscheidungslogs, nicht im Code und nicht im Handbuch; dort kommen die Werte aus Variablen.
- **Befund:** M6-11 nahm `EARTHX_PUBLIC_NAME` zugleich als Anzeigename und als Token. Ein Name mit Punkt ist als Token ungültig (RFC 9309 §2.2.1: `identifier = 1*(%x2D / %x41-5A / %x5F / %x61-7A)`, also nur `a`–`z`, `A`–`Z`, `_`, `-`).
- **Umsetzung:**
  - Neue Pflichtvariable `EARTHX_CRAWLER_AGENT` (`compose.prod.yaml`, `.env.prod.example`). `EARTHX_PUBLIC_NAME` bleibt reiner Anzeigename und geht nur an den Proxy.
  - User-Agent `<Token>/<Commit> (+https://<Domain>/about/crawler)`, lokal weiter `dev` als Fassung. `gateway` ist unverändert; für es ist der User-Agent ein Wert.
  - `check-secrets.sh`: Token `^[A-Za-z_-]+$`, 1 bis 32 Zeichen; ein Punkt hat eine eigene Meldung, die auf den Anzeigenamen verweist. Der Anzeigename darf Punkt und Bindestrich enthalten (Form wie bisher). Der Name der Variablen heißt `…_AGENT`, nicht `…_TOKEN` (Antwort Otto 02.12.2026 auf die Rückfrage): Ein Name mit `TOKEN` zählt in `check-secrets.sh`, im Scanner von `test_deploy_setup.py` und im Test „kein Wert eines Secrets in `compose.prod.yaml`“ weiter als Secret, es gibt dort keine Ausnahme. Ein Test hält das fest (ein Wert unter `EARTHX_CRAWLER_TOKEN` fällt auf).
  - Seite `/about/crawler`: der Name als Überschrift, Titel und im ersten Satz; das Token im User-Agent, in der Regel „We match groups against the token“ und als Beispielzeile `User-agent: <Token>` unter „How to limit or block us“. Maskierung wie bisher (jeder Wert mit `| html`).
  - CI: in `.github/workflows/ci.yml` nur die Platzhalter-Zeile des Schritts „Production overlay resolves“ (Erlaubnis Otto, wie §7e); der Abgleich-Test aus §7e verlangt den Platzhalter und fällt ohne ihn rot.
  - `docs/betrieb.md` §10.2 N1 (beide Werte, nur über Variablen), N8, §11; Nachtrag `adr/0042` §7.3.
- **Tests:** Der Proxy-Check rendert die Seite mit einem Anzeigenamen mit Punkt und einem eigenen Token und verlangt die Überschrift mit dem Namen, den User-Agent und die Zeile `User-agent:` mit dem Token und dass der Name nirgends als Token steht (zwei neue `ok`-Zeilen, §5). `test_crawler_page.py`: Variablen der Seite, Überschrift gegen Token, Gegenprobe mit vertauschten Werten. `test_compose_prod.py`: User-Agent ohne den Anzeigenamen; mit einem Namen mit Punkt ist `product_token` ein Bezeichner nach RFC 9309; ohne Token bricht Compose ab. `test_deploy_check_secrets.py`: Token mit Punkt, Ziffer, `/`, Leerzeichen, `@`, `:`, zu lang, fehlend, leer; Name mit Punkt und Bindestrich gültig; keine Meldung nennt einen Wert.
- **Prüflauf für Otto:** der Block `m6-11-proxy` aus §5 gilt unverändert; Aufruf:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 502 -Name m6-11-proxy
```

- **Offen, nicht gebaut:** die Folgeaufgabe in §9 (Gruppen für das bisherige Token beachten); die Umstellung der Oberfläche auf den neuen Namen.

## 8. Entscheidungen in der Umsetzung (Claude, gelten bis Otto widerspricht)

- Die Seite zeigt keine IP-Adresse, nur den Namen des Servers; Adressen ändern sich mit einem Umzug, der Name nicht.
- Kontakt, Name und Name des Servers prüft `check-secrets.sh` nur auf ihre Form; ob die Adresse zustellt, prüft Otto mit einer Probe-Mail (N2).
- Keine Zusage einer Frist auf der Seite („we add it to the table“), weil keine entschieden ist.

## 9. Folgen (eigene Aufgaben, nicht hier)

| Punkt | Wofür |
|---|---|
| `robots.txt`-Regeln auch für frühere Namen beachten (Liste früherer Tokens), bevor sich das Token je ändert; seit §7f gilt das für `EARTHX_CRAWLER_AGENT`, nicht für den Anzeigenamen. **Gebaut mit M6-32** (`EARTHX_CRAWLER_AGENT_FORMER`, `plans/m6/m6-32-robots-fruehere-tokens.md`) | Q1; `gateway` |
| Die `robots.txt`-Prüfung beachtet beim Wechsel des Tokens auch Gruppen für das bisherige Token. **Gebaut mit M6-32** | §7f |
| Ein Schalter, der einen Host sofort von allen Abrufen ausnimmt (heute nur über `hosts.yaml` mit bis zu 300 s Abstand) | Beschwerde eines Betreibers, `docs/betrieb.md` §11 |
| Warnung in `policy_from_registry` nur für Hosts der Allowlist (heute Fehlalarm für GeoSphere bei 2 Instanzen) | §7d |
| Takt je Adresse für Hosts, die sich eine Adresse teilen: gebaut für Harvest, Link-Prüfung und Kartenbild (QS-1b). **Gebaut mit M6-26 PR 2:** Anzeige-Aufträge des `worker` halten den Takt der Adresse über den Aufseher; die Politik des `tiler` gruppiert (heute ohne Wirkung, alle Hosts voller Einträge haben eine Zeile) | `plans/querschnitt/takt-je-adresse.md` §3.7, §12 (F19) |
| Lesen der Datendateien in Aufträgen des `worker` (Ausschnitte, Berechnungen) an `hosts.yaml` binden: heute die Vorgabe der `Policy` (6 je Host und Auftrag), ohne Abstand und ohne gemeinsamen Zähler; die Seite sagt es so. **Gebaut mit M6-26 PR 1:** jeder Lesevorgang eines Laufs wartet auf den Takt seines Hosts in Postgres, mit Verbindungen und Abstand aus `hosts.yaml`, gemeinsam mit allen Prozessen; die Seite sagt es so | §7c, Befund zu Q9; `plans/m6/m6-26-worker-und-kacheln-takt.md` |

## 10. Quellen

**Im Repo (P):** wie „Grundlage“; dazu `backend/earthx/discovery/{harvest,linkcheck,registers,display_run,propose}.py`, `backend/earthx/readers/mapimage.py`, `backend/earthx/catalog/hosts.py`, `backend/tests/test_deploy_release.py`.

**In der Sitzung (M):** Docker 29.9.3, `caddy:2.11.9-alpine` (Digest wie `compose.prod.yaml`): Template mit `readFile`, `splitFrontMatter`, `env` und `html` gegen die echte `hosts.yaml`; Maskierung und Gegenprobe; Verzeichnis-Mount eines Git-Klons über `git checkout` hinweg; `check.sh` vollständig.

**Extern (S, nicht abgerufen):** RFC 9309, RFC 6585, RFC 9110, `gai.conf(5)`, RFC 3484.
