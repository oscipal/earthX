# M6-11 — Ausgehende IP und Höflichkeit

**Stand:** 01.12.2026, **Fassung 1, Entwurf mit Rückfragen Q1–Q7 (§7)**. Gebaut wird erst nach Ottos Antworten. **Aufgabe:** M6-11 laut `docs/plans/m6/m6-server-und-konten.md` §5. **Stufe B**, ein Draft-PR.

**Grundlage:** M6-Plan §4.6, §5 (M6-11), §9.1 Punkt 9, §11 (O4); `adr/0042` §7.3 (F11 = 1); `adr/0033` §14 („Kontaktweg für Anbieter“); `docs/plans/m6/m6-04-proxy-tls.md` §8 (Übergabe „`/about/crawler`“); `docs/plans/m6/m6-05-server-einrichten.md` §3.4, §5.3, §6.3; `deploy/proxy/` (`Caddyfile`, `check.sh`, `compose.check.yaml`); `backend/tests/compose/test_proxy.py`; `deploy/setup.sh`; `deploy/firewall/`; `docs/betrieb.md`; `compose.prod.yaml`; `docker-compose.yml`; `backend/earthx/gateway/policy.py`, `client.py`, `gdal.py`; `backend/catalog/hosts.yaml`; `docs/lokale-pruefung.md`.

**Im PR (geplant):** dieser Plan; `deploy/proxy/about/crawler.html` (neu), `deploy/proxy/Caddyfile`, `check.sh`, `compose.check.yaml`; `compose.prod.yaml` (`EARTHX_USER_AGENT`, Mounts und Werte des Proxys); `.env.prod.example`; `deploy/check-secrets.sh` (nur die neuen Pflichtnamen); `deploy/setup.sh` (nur Q7); Tests (`backend/tests/compose/test_proxy.py`, `test_compose_prod.py`, neu `backend/tests/compose/test_crawler_page.py`, ggf. `test_deploy_setup.py`, `test_deploy_check_secrets.py`); `docs/betrieb.md` (neuer Abschnitt Ausgehende Anfragen, Go-Live-Schritte in §10); eine Zeile im Entscheidungslog.
**Unverändert:** `backend/earthx/` (`gateway` und alle Module), `frontend/` (auch `vite.config.ts`), `.github/`, `.claude/`, `CLAUDE.md`, `deploy/backup/`, `deploy/monitoring/`, `deploy/release.sh` (M6-08, M6-09 laufen gleichzeitig), `docker-compose.yml`. Kein Konto, keine Bestellung, keine Quelle abgerufen (`adr/0002`); keine Adresse, kein Hostname, keine Domain, keine Mail-Adresse im Repo.

Belegstufen wie in `adr/0042`: **M** in dieser Sitzung gemessen, **P** im Repo gelesen, **S** Doku bzw. Vorwissen, aus der Sitzung nicht geprüft, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Infoseite `/about/crawler`**, Englisch, vom Proxy ausgeliefert, ohne `api` und ohne Frontend-Quelltext. Name der Plattform, Domain und Kontakt kommen aus Variablen; die Tabelle der Grenzen je Host liest der Proxy bei jedem Abruf aus `backend/catalog/hosts.yaml` des ausgerollten Commits (Caddy-Templates, Q4). Feste Regeln (Vorgaben für Hosts ohne Eintrag, `robots.txt`, `429`) stehen im Text und ein Test gleicht jede Zahl mit dem Code ab.
2. **`EARTHX_USER_AGENT` in Produktion** = `<Name>/<Fassung> (+https://<Domain>/about/crawler)`, in `compose.prod.yaml` aus Variablen zusammengesetzt, für jeden Dienst, der ihn heute liest. `gateway` bleibt unverändert: es setzt den Wert schon auf jede Anfrage und für GDAL [P].
3. **Proxy:** eine Route `/about/crawler`, auch während der Sperre aus F6 offen (Q5). Der Gleichlauf-Test mit `vite.config.ts` bleibt so streng wie heute; statische Seiten stehen in einer eigenen, geschlossenen Liste, und eine Seite darf nur eine Datei ausliefern, nie weiterleiten.
4. **Handbuch:** eine Ausgangsadresse für alles, keine Rotation, keine zweite Adresse; IPv4 bevorzugt; Reverse-DNS mit passendem Vorwärtseintrag und Prüfbefehl als Go-Live-Schritt in §10; Vermerk „vor dem ersten Harvest vom Server liegt die Antwort des Hosters (O4) vor“.
5. **Sperre privater Netze (M6-05):** ein Test, dass kein Dienst der Compose-Dateien das Netz des Rechners nutzt oder eine Brücke außerhalb von `docker0`/`br-+` hat; dazu ein Go-Live-Schritt, der die Sperre aus den laufenden Diensten heraus prüft (Abnahme 9.1 Punkt 9).

## 1. Umfang

| Teil | Datei | Stand |
|---|---|---|
| Infoseite | `deploy/proxy/about/crawler.html` | Entwurf §3.1 |
| Route, Ausnahme von der Sperre | `deploy/proxy/Caddyfile` | Entwurf §3.3 |
| User-Agent | `compose.prod.yaml`, `.env.prod.example`, `check-secrets.sh` | Entwurf §3.2 |
| Gleichlauf-Test, Seitentest | `test_proxy.py`, `test_crawler_page.py` | Entwurf §3.4, §4 |
| Prüfung mit echtem Caddy | `check.sh`, `compose.check.yaml`, `local-check`-Block §5 | Entwurf |
| Sperre privater Netze für alle Dienste | `test_compose_prod.py`; Go-Live-Schritt | Entwurf §3.6 |
| IPv4 bevorzugt auf dem Rechner | `deploy/setup.sh` (Q7) | Entwurf §3.5 |
| Handbuch | `docs/betrieb.md` | Entwurf §3.5, §6 |
| PTR beim Hoster setzen, Funktionsadresse einrichten, Antwort des Hosters (O4) | — | Otto, Go-Live |

## 2. Befund [P]

| Stelle | Stand | Folge |
|---|---|---|
| `gateway/client.py` | setzt `User-Agent` auf jede Anfrage aus `Policy.user_agent`; kein Aufrufer kann ihn überschreiben (`adr/0025` F9) | nichts zu ändern; Test besteht schon (`tests/earthx/gateway/test_user_agent.py`) |
| `gateway/gdal.py` | `GDAL_HTTP_USERAGENT` = derselbe Wert | Lesen über GDAL trägt ihn auch |
| `gateway/policy.py` | `EARTHX_USER_AGENT`, Vorgabe `EarthX/0.1 (+https://github.com/oscipal/earthX)`; höchstens 256 Zeichen, druckbares ASCII, **kein `@`**; jeder Prozess prüft ihn beim Start | die Mail-Adresse steht nie im User-Agent, nur auf der Seite |
| `product_token` | Gruppen in `robots.txt` werden gegen den Text **vor dem ersten `/` oder Leerzeichen** abgeglichen | der Name im User-Agent ist zugleich das Token, gegen das Betreiber in `robots.txt` sperren (Q1) |
| HTTP-Clients | nur `gateway` importiert `httpx`; kein `requests`, `urllib.request`, `aiohttp` in `backend/earthx` | alle Anfragen an Quellen laufen über `gateway`; Ausnahme ist der eigene Objektspeicher (B8, `adr/0015`) |
| `docker-compose.yml` | `EARTHX_USER_AGENT: ${EARTHX_USER_AGENT:-}` bei `api`, `tiler`, `worker`, `harvester`, `materialize`, `harvest`, `harvest-tick`, `-linkcheck`, `-display`, `-propose`, `-registers` und den Messdiensten; nicht bei `postgres`, `pgstac-migrate`, `catalog-load`, `harvest-report`, `-grants`, `-cycle`, `-spellings`, `onboarding-queue` (`network_mode: none`), Objektspeicher-Diensten | `compose.prod.yaml` setzt heute keinen Wert: der Server ginge mit der Vorgabe hinaus |
| Politik je Aufrufer | Harvest, Linkprüfung, Register, Anzeige-Probe, Kartenbilder: `robots.txt` gelesen, `429` nicht sofort wiederholt; Hosts ohne Eintrag in `hosts.yaml` 1 Verbindung, 1 s Abstand (`linkcheck`, `registers`, `propose`); Dateiprüfung (`propose.file_policy`) ohne `robots.txt` (`HEAD` und `Range` auf Dateien); Kacheln und Suche (`api`, `tiler`) mit `connections` aus `hosts.yaml`, ohne Abstand (M5-36 G3) | die Seite muss das so ehrlich sagen; die Zahlen kommen aus dem Code (§3.1) |
| `robots_exceptions` | eine Quelle des Harvest darf den dokumentierten Metadaten-Pfad trotz `Disallow` lesen; `Crawl-delay` gilt weiter (Otto, 18.11.2026; `adr/0025` §6.2) | auf der Seite nennen, mit Weg, wie ein Betreiber das abstellt |
| `hosts.yaml` | 11 Hosts; `reason` nennt interne Verweise und einen Personennamen | auf der Seite nur Host, Verbindungen, Abstand, Zeitlimit, nie `reason` |
| Netze | nur `proxy` hängt am IPv6-Netz `edge`; alle anderen Dienste nur IPv4 (`test_only_the_proxy_takes_visitors_over_ipv6`) | Anfragen an Quellen gehen immer über IPv4 hinaus, über die Hauptadresse des Servers (Masquerade) [A] |
| `DOCKER-USER` | sperrt private Netze für Pakete aus `docker0` und `br-+` (M6-05) | ein Dienst mit `network_mode: host` oder eigener Brücke würde die Sperre umgehen; heute hat keiner das, aber nichts hält es fest |
| `current.env` | `release.sh` schreibt `EARTHX_RELEASE_COMMIT`; `dc` liest die Datei als zweites `--env-file` | als Fassung im User-Agent nutzbar, ohne `release.sh` zu ändern (Q2) |

## 3. Entwurf

### 3.1 Die Seite

`deploy/proxy/about/crawler.html`, Englisch, schlichtes HTML ohne Skript und ohne Inline-Stil (die berichtende CSP bleibt still). Inhalt:

1. **Who we are:** `<Name>` ist eine offene Plattform für Geo- und Satellitendaten; Code öffentlich (Link auf das Repo, AGPL); User-Agent im Wortlaut als Muster `<Name>/<version> (+https://<domain>/about/crawler)`.
2. **What we fetch and why:** (a) Kataloge offener Daten (CKAN, STAC, CSW …), um Datensätze zu finden und zu verlinken; (b) Linkprüfung und Probe, ob ein Kartendienst anzeigbar ist; (c) auf Anfrage einer Besucherin Kacheln und Ausschnitte aus offenen Datenquellen (COG, STAC). Kein Login, keine Formulare, kein Inhalt hinter Bezahlschranken.
3. **Limits per host:** Tabelle aus `hosts.yaml` (Host, gleichzeitige Verbindungen, Mindestabstand, Zeitlimit), dazu die Vorgabe für alle übrigen Hosts der Harvest-Schritte (1 Verbindung, 1 s); „for all instances together“.
4. **robots.txt (RFC 9309):** welche Schritte es lesen; Gruppen gegen das Token `<Name>`; `Crawl-delay` gilt als Mindestabstand, wenn größer; bei `5xx` oder Nichterreichbarkeit „complete disallow“, bei `4xx` (außer `429`) erlaubt — genau wie `gateway` es tut (§4 prüft es). Die Ausnahme für dokumentierte Metadaten-APIs einzelner Quellen, mit `Crawl-delay`.
5. **429 and Retry-After:** Harvest-Schritte wiederholen nicht sofort; sie warten `Retry-After` (ganze Sekunden) oder verdoppeln; Kacheln versuchen es höchstens wenige Male nach Sekunden. Zahlen aus `gateway/client.py`.
6. **How to block us or tell us a limit:** `robots.txt` mit dem Token; `429` mit `Retry-After`; Mail an die Funktionsadresse (Q3) mit Host und gewünschter Grenze; wir tragen sie in `hosts.yaml` ein (öffentlich nachvollziehbar). Feste Ausgangsadresse, Reverse-DNS auf die Domain (Q6), keine Rotation.
7. **Contact:** nur die Funktionsadresse bzw. der Weg aus Q3, kein Personenname.

**Woher die Werte kommen:**

| Wert | Quelle | Gepflegt |
|---|---|---|
| Name, Domain, Kontakt | Variablen des Proxys (`{{env …}}`, HTML-maskiert) aus `compose.env` | einmal von Otto |
| Tabelle je Host | `hosts.yaml` des ausgerollten Commits, bei jedem Abruf gelesen (Q4 = 1) | nie doppelt |
| Vorgaben, `robots.txt`, `429` | Text der Seite; jede Zahl in einem Element mit `data-from="…"`, das `test_crawler_page.py` gegen die Konstante bzw. die gebaute `Policy` im Code prüft | Test rot, sobald Code und Seite auseinandergehen |

Probe in der Sitzung [M]: Caddy 2.11.9 (gepinntes Image) rendert mit `templates`, `readFile` und `splitFrontMatter` die Tabelle aus der echten `hosts.yaml` und maskiert Werte aus der Umgebung (`<` → `&lt;`).

### 3.2 User-Agent

In `compose.prod.yaml` ein Anker, für jeden Dienst, der `EARTHX_USER_AGENT` in `docker-compose.yml` liest:

```yaml
x-user-agent: &user-agent ${EARTHX_PUBLIC_NAME:?…}/${EARTHX_RELEASE_COMMIT:?…} (+https://${EARTHX_DOMAIN:?…}/about/crawler)
```

- Name ohne `/`, Leerzeichen und `@` (sonst wäre das Token ein anderes); `check-secrets.sh` prüft die Form, ohne den Wert auszugeben; jeder Prozess prüft beim Start weiter selbst.
- Fassung nach Q2 (Empfehlung: Commit des Release aus `current.env`).
- Lokal und in CI bleibt die Vorgabe aus `policy.py`.
- Nicht über `gateway` und darum ohne diesen User-Agent: der Objektspeicher (eigener Dienst, B8) und Caddys ACME-Anfragen an Let's Encrypt. Beides sind keine Datenquellen; die Seite nennt es nicht.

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

Mounts des Proxys: `./deploy/proxy/about:/var/www/about:ro` und `./backend/catalog:/var/www/catalog:ro` (Verzeichnisse, damit ein `git checkout` von `release.sh` neue Dateien sichtbar macht; ein Datei-Mount bliebe am alten Inode hängen [S]). Über den Matcher erreicht ein Besucher nur diese eine Datei; `readFile` liest nur unter `/var/www`. Neue Werte des Proxys: `EARTHX_PUBLIC_NAME`, `EARTHX_CONTACT` (Name nach Q3).

### 3.4 Gleichlauf-Test

Heute: die Pfade von `@api`/`@tiler` = die Schlüssel von `server.proxy` in `vite.config.ts`, und `handle`-Blöcke genau `/health`, `@api`, `@tiler`, Frontend. Neu, ohne Aufweichen:

- `STATIC_PAGES = {"/about/crawler": "deploy/proxy/about/crawler.html"}` als geschlossene Liste; die `handle`-Blöcke sind genau `/health`, die statischen Seiten, `@api`, `@tiler`, Frontend.
- Ein Block einer statischen Seite enthält genau `root`, `rewrite` auf ihre Datei, `templates`, `header`, `file_server`; **kein `reverse_proxy`**, kein zweiter Pfad, kein `/*`. Die Datei liegt im Repo.
- Eine statische Seite ist kein Schlüssel von Vite und liegt unter keinem Präfix von `@api`/`@tiler`/Vite (sonst gingen Entwicklung und Server auseinander).
- Gegenproben (je ein Test rot): eine Seite mit `reverse_proxy`, eine nicht gelistete `handle`-Route, eine Seite unter `/stac/…`, eine neue Vite-Route ohne Proxy-Regel (wie heute).

### 3.5 Handbuch und Rechner

- **`docs/betrieb.md`, neuer Abschnitt „Ausgehende Anfragen“:** eine Ausgangsadresse für alles (IPv4 des Servers; Container gehen per Masquerade über sie hinaus); keine Rotation, keine zusätzliche IP, kein Proxy oder VPN, um Grenzen zu verteilen; Grenzen gelten je Ziel-Host (`hosts.yaml`, Plätze in Postgres), nie je Adresse; ausgehend IPv4 bevorzugt (GitHub nur IPv4 [S]; Datendienste laufen ohnehin nur über IPv4, §2); was bei einer Beschwerde zu tun ist (Grenze in `hosts.yaml`, Host sperren, Antwort über die Funktionsadresse). Vermerk: **vor dem ersten Harvest vom Server liegt die Antwort des Hosters zu O4 vor**.
- **Go-Live in §10** (eigene Schrittnummern mit Präfix, damit M6-08 und M6-09 nicht kollidieren): Antwort O4 da; PTR für IPv4 und IPv6 in Robot auf die Domain (Q6); Prüfbefehl Vorwärts/Rückwärts ohne Ausgabe der Adresse; Seite ohne Anmeldung erreichbar; User-Agent der laufenden Dienste endet auf `/about/crawler)`; Sperre privater Netze aus jedem Dienst mit ausgehenden Anfragen (§3.6).
- **`deploy/setup.sh` (Q7):** `/etc/gai.conf` mit IPv4 vor IPv6 für Programme des Rechners mit glibc (`git`, `apt`, `curl`); ein Schritt mit drei Zeilen, Test in `test_deploy_setup.py`.

Prüfbefehl Reverse-DNS (Entwurf; gibt keine Adresse aus):

```bash
for fam in 4 6; do
  ip=$(ip -$fam route get $([ $fam = 4 ] && echo 192.0.2.1 || echo 2001:db8::1) 2>/dev/null | sed -n 's/.* src \([^ ]*\).*/\1/p')
  name=$(dig +short -x "$ip" | sed 's/\.$//')
  rr=$([ $fam = 4 ] && echo A || echo AAAA)
  if [ -n "$name" ] && dig +short "$rr" "$name" | grep -qxF "$ip"; then
    [ "$name" = "$EARTHX_DOMAIN" ] && echo "ok      IPv$fam: PTR = Domain, Vorwärtseintrag passt" || echo "FEHLER  IPv$fam: PTR zeigt nicht auf die Domain"
  else echo "FEHLER  IPv$fam: kein PTR oder Vorwärtseintrag passt nicht"; fi
done
```

(`ip route get` auf eine Dokumentationsadresse sendet nichts; es nennt die Quelladresse, die der Kernel wählen würde.)

### 3.6 Sperre privater Netze für alle Dienste

- **Test** (`test_compose_prod.py`): für jeden Dienst aus Basis und Überlagerung kein `network_mode: host`/`container:`/`service:`, nur Netze mit Treiber `bridge` (oder ohne Angabe) und ohne `com.docker.network.bridge.name`, damit jede Brücke `br-…` heißt und `DOCKER-USER` greift; `network_mode: none` bleibt erlaubt. Gegenprobe: ein Dienst mit `network_mode: host` macht ihn rot.
- **Go-Live-Schritt** (Abnahme 9.1 Punkt 9): aus jedem laufenden Dienst mit ausgehenden Anfragen (`api`, `tiler`, `worker`, `harvester`, `proxy`) und einem Einmal-Lauf des Profils `harvest` je eine Verbindung zu `10.0.0.1:80` und `169.254.169.254:80` (aus `proxy` zusätzlich `fc00::1`); zählt nur, wenn der Zähler von `EARTHX-BLOCKED` steigt (wie M6-05 §5.3). Ausgabe nur `ok`/`FEHLER` je Dienst und Ziel.

## 4. Tests

- `test_crawler_page.py`: Variablen der Seite = Variablen des Proxy-Dienstes; Werte HTML-maskiert (`| html`); keine Mail-Adresse, kein Personenname, keine Domain, kein `reason` aus `hosts.yaml`; jede Zahl mit `data-from` gleich dem Code (Vorgaben der Harvest-Politik, `RETRY_STATUS`, Umgang mit `5xx`/`4xx` von `robots.txt`, Wartezeiten bei `429`); die Liste der Schritte mit `robots.txt` gleich den Politiken mit `obey_robots=True`; Muster des User-Agents auf der Seite = Anker in `compose.prod.yaml`; Gegenproben.
- `test_proxy.py`: §3.4; Route außerhalb der Sperre; Mounts nur lesend.
- `test_compose_prod.py`: User-Agent für jeden Dienst, der ihn in der Basis liest, gleich dem Anker; das Ergebnis besteht `check_user_agent` mit Beispielwerten; §3.6.
- `check.sh` mit echtem Caddy: Seite ohne Anmeldung `200`, `text/html`, Zeilen der Tabelle = Hosts der eingebundenen `hosts.yaml`, Name und Kontakt eingesetzt und maskiert, Sicherheitskopfzeilen, `/about/crawler/x` und `/about/crawler.html` nicht offen.
- Lauf vor dem PR: Tests der geänderten Bereiche (`tests/compose`, `test_deploy_setup.py`, `test_deploy_check_secrets.py`, `tests/earthx/gateway`), `test_module_boundaries.py`, `ruff check backend`, `lint-imports`, `check.sh` über `compose.check.yaml`; nacheinander. Frontend bleibt unberührt, darum keine Typprüfung und kein Lint dort, außer Otto wünscht es.

## 5. Prüflauf für Otto

Nach dem Bau als `local-check`-Block (Name `m6-11-proxy`, Aufbau wie `m6-04-proxy`, nur `docker compose -f deploy/proxy/compose.check.yaml run --rm --no-deps check`). Aufruf folgt mit der PR-Nummer.

## 6. Go-Live (für M6-13)

Kommt als Tabelle nach `docs/betrieb.md` §10 (§3.5). Reihenfolge: Antwort O4 → PTR in Robot → Prüfbefehl → Seite → User-Agent → Sperre aus den Diensten → Rückmeldung (nur `ok`/`FEHLER`-Zeilen) an M6-13.

## 7. Rückfragen

**Q1 — Welcher öffentliche Name steht im User-Agent (Token für `robots.txt`) und auf der Seite?**
1. Nur Variable `EARTHX_PUBLIC_NAME`, Pflichtwert ohne Vorgabe in Produktion; Otto entscheidet bis vor dem ersten Harvest vom Server und ändert ihn danach nicht mehr ohne Übergang **(Empfehlung)**. Grund: Betreiber sperren in `robots.txt` gegen dieses Token; ein späterer Wechsel hebt ihre Regeln still auf.
2. Jetzt „EarthX“ (wie die Vorgabe lokal).
3. Jetzt der Name zur Domain.

**Q2 — Was ist die „Fassung“ im User-Agent?**
1. Commit des laufenden Release (`EARTHX_RELEASE_COMMIT` aus `current.env`, 40 Zeichen); keine Pflege, eindeutig auf den Code zurückzuführen **(Empfehlung)**
2. eine feste Nummer in `compose.env`, die Otto bei Änderungen am Abrufverhalten von Hand erhöht
3. keine Fassung

**Q3 — Kontaktweg auf der Seite?**
1. Funktionsadresse unter der Domain (z. B. `crawler@…`), Weiterleitung beim Registrar an Ottos Postfach; Wert nur in `compose.env` als `EARTHX_CONTACT`; Otto prüft, ob die Weiterleitung kostenlos ist [S], sonst Rückfrage **(Empfehlung)**
2. Issues im öffentlichen Repo (keine Mail; Betreiber brauchen ein GitHub-Konto, alles öffentlich)
3. Formular: braucht Route, Ablage, Spamschutz und Datenschutztext; erst mit M6-12 oder Teil 2

**Q4 — Wie kommt die Tabelle je Host auf die Seite?**
1. Der Proxy liest `hosts.yaml` des ausgerollten Commits bei jedem Abruf (Caddy-Templates, in der Sitzung geprobt); nichts doppelt, nichts für die Onboarding-Läufe zu tun **(Empfehlung)**
2. Ein Skript erzeugt die HTML-Datei, sie liegt im Repo, ein Test vergleicht; jeder PR, der `hosts.yaml` ändert (täglich durch Onboarding), muss sie neu erzeugen
3. keine Tabelle, nur Link auf `hosts.yaml` im Repo

**Q5 — Ist `/about/crawler` schon während der Sperre aus F6 offen?**
1. Ja, wie `/health`; nur diese eine Seite, ohne Daten der Plattform; sonst sähe ein Betreiber vor M6-12 nur `401` **(Empfehlung)**
2. Nein, erst mit M6-12

**Q6 — Worauf zeigt der Reverse-DNS?**
1. Auf die Domain selbst, für IPv4 und IPv6; `A`/`AAAA` passen schon (M6-04), kein neuer Name **(Empfehlung)**
2. Auf einen eigenen Namen (z. B. `crawler.<Domain>`) mit eigenem `A`/`AAAA`; widerspricht „ein Ursprung ohne Subdomains“ (`adr/0042` §7.2)

**Q7 — IPv4 bevorzugt auch für Programme des Rechners?**
1. Ja: `setup.sh` schreibt `/etc/gai.conf` (IPv4 vor IPv6) für `git`, `apt`, `curl`; Container mit Anfragen an Quellen sind ohnehin nur IPv4 **(Empfehlung)**
2. Nein, nur Vermerk im Handbuch

## 8. Quellen

**Im Repo (P):** wie „Grundlage“ oben; dazu `backend/earthx/discovery/{harvest,linkcheck,registers,display_run,propose}.py` (Politiken), `backend/earthx/readers/mapimage.py`, `deploy/release.sh` (`current.env`, Checkout).

**In der Sitzung (M):** Docker 29.9.3, `caddy:2.11.9-alpine` (Digest wie `compose.prod.yaml`): Template-Probe mit `readFile`, `splitFrontMatter`, `env` und `html` gegen die echte `hosts.yaml`.

**Extern (S, nicht abgerufen):** RFC 9309 (robots.txt), RFC 6585 und RFC 9110 (`429`, `Retry-After`), glibc `gai.conf(5)`, Docker-Doku zu Bind-Mounts einzelner Dateien.
