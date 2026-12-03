# M6-04 — Proxy, TLS, Domain, öffentliche Adressen

**Stand:** 01.12.2026, **fertig** (Antworten Otto L1–L4 vom 01.12.2026, §7a). **Aufgabe:** M6-04 laut `docs/plans/m6/m6-server-und-konten.md` §5. **Stufe B**, ein Draft-PR ([#485](https://github.com/oscipal/earthX/pull/485)).

**Grundlage:** `adr/0042` §6, §7.1–§7.3; M6-Plan §4.7, §5 (M6-04), §7; `docs/plans/m6/m6-03-produktions-compose.md`; `docs/plans/m6/m6-05-server-einrichten.md` (§3.3–§3.5, §6.3, §8); `frontend/vite.config.ts`; `docs/plans/m5/m5-25-json-ld-sitemap.md` §4.1; `adr/0015` §6.3–§6.6; `adr/0034` §9 (T3); `docs/lokale-pruefung.md`.

**Vorgabe (Otto, 30.11./01.12.2026):** Teil 1 wird ohne Server fertig gebaut; bestellt wird kurz vor dem Launch. Alles, was Server oder DNS braucht, steht in §6 „Für die Go-Live-Anleitung (M6-13)“. Die öffentliche Domain ist **munin.earth** (Porkbun, DNSSEC an); intern bleibt der Name earthX. Im Repo steht die Domain nur als Variable `EARTHX_DOMAIN` mit Pflichtprüfung; der Name steht nur in diesem Plan, als Beispiel.

**Im PR:** `deploy/proxy/` (`Caddyfile`, `check.sh`, `compose.check.yaml`), der Dienst `proxy`, sein Netz `edge` und die öffentlichen Adressen in `compose.prod.yaml`, die IPv6-Sperrliste in `deploy/firewall/docker-user.sh` und `ip6tables` in `deploy/setup.sh` (L2), `backend/tests/compose/test_proxy.py`, Anpassungen in `test_compose_prod.py` und `test_deploy_setup.py`, dieser Plan, Nachträge in `adr/0042` §7.2 und `m6-05-server-einrichten.md` §3.4, zwei Zeilen im Entscheidungslog.
**Unverändert:** `backend/` außer den Tests, Quelltext von `frontend/`, `docker-compose.yml`, `.github/`, `.claude/`, `CLAUDE.md`. Nichts bestellt, kein Konto, kein DNS-Eintrag, keine Adresse eines Servers, kein Secret.

Belegstufen wie in `adr/0042`: **M** in dieser Sitzung gemessen, **P** im Repo gelesen, **S** Suchtreffer oder Vorwissen (Seiten der Anbieter aus der Sitzung nicht geprüft), **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Caddy 2.11.9** (Alpine, per Digest gepinnt) als Dienst `proxy` in `compose.prod.yaml`, einziger Dienst mit veröffentlichten Ports (80, 443, 443/udp für HTTP/3). Zertifikate, ACME-Konto und Logs auf benannten Volumes.
2. **`/` aus dem Frontend-Image** als Image-Mount (`type: image`, `subpath: srv`); keine eigene Proxy-Build-Stufe (§2.2). Die 14 Pfade aus `vite.config.ts` gehen an `api` bzw. `tiler`, dazu `/health` an `api`.
3. **TLS** von Let's Encrypt über die Pflichtvariable `EARTHX_ACME_CA`: erst Staging, dann Produktion. HSTS, `nosniff`, `Referrer-Policy`, CSP nur berichtend, `zstd`/`gzip`; Cache-Kopfzeilen des `tiler` gehen unverändert durch.
4. **Zugangssperre** bis M6-12: Basic Auth vor allem außer `/health`, Hash aus `EARTHX_SECRETS_DIR/proxy/basic_auth` (Otto, M6-06). Ohne die Datei startet der Proxy nicht.
5. **Öffentliche Adressen:** `EARTHX_PUBLIC_URL` = `EARTHX_TILER_URL` = `https://${EARTHX_DOMAIN}`; `S3_PUBLIC_ENDPOINT` bleibt der Endpunkt von Hetzner (M6-03) und steht in der CSP. Signierte Links: Analyse und Prüfschritt §6.4.
6. **Logs:** IPv4 auf /24, IPv6 auf /48 gekürzt, ohne Query, ohne Kopfzeilen; Access-Log täglich rotiert, höchstens 7 Tage. Derselbe Filter gilt für Caddys Fehler-Log, das sonst die volle Anfrage schreibt [M].
7. **Tests:** Gleichlauf Proxy ↔ `vite.config.ts` (rot bei neuer Route der A-Reihe), Kopfzeilen, Sperre, Logs, „nur der Proxy veröffentlicht Ports“; dazu `check.sh`, das die Caddyfile mit echtem Caddy ohne Domain prüft, in der Sitzung und als `local-check`-Block für Otto (§5).
8. **Antworten (§7a):** L1 = 1 (`robots.txt` und Sitemap hinter der Sperre), L2 = 1 (Proxy auf einem eigenen Netz mit IPv6, §2.11; dazu die IPv6-Sperre der Container vervollständigt), L3 = 1 (CSP-Berichte nur in der Konsole bis T3), L4 = 1 (kein `www`). Ottos lokale Probe: 37 × `ok` (§5).

## 1. Umfang

| Teil | Datei | Stand |
|---|---|---|
| Proxy | `deploy/proxy/Caddyfile` | gebaut |
| Dienst, Ports, Volumes, Secret, öffentliche Adressen | `compose.prod.yaml` | gebaut |
| Prüfung ohne Domain und Server | `deploy/proxy/check.sh`, `deploy/proxy/compose.check.yaml` | gebaut, in der Sitzung gelaufen (§4) |
| Tests | `backend/tests/compose/test_proxy.py`; `test_compose_prod.py` (`OWN_SERVICES`, Secrets, Speicher); `test_deploy_setup.py` (öffentliche Hosts der Prüfung) | gebaut |
| Hash der Sperre, `.env` auf dem Server | Datei unter `EARTHX_SECRETS_DIR` | Otto, M6-06 / Go-Live §6 |
| Bau und Pinnen des Frontend-Images, `docker compose config` in CI | — | M6-07 (M6-03 H4) |
| DNS, erster Start, Zertifikat | — | Go-Live §6 |
| Aufheben der Sperre | — | M6-12 |

## 2. Entscheidungen in der Umsetzung

### 2.1 Caddy und Fassung

`caddy:2.11.9-alpine@sha256:003a9780…36f0` (Multi-Arch-Index). 2.11.9 ist am 01.12.2026 die neueste Fassung: `caddy:2-alpine` zeigt auf denselben Digest, `2.11.10` und `2.12.0` gibt es nicht [M]. Die Variante `-alpine`, weil `check.sh` die Werkzeuge von BusyBox braucht (`wget` mit TLS, `nc`); im Betrieb nutzt niemand sie. Ein neuer Digest kommt wie beim Node-Image in einem eigenen PR. `compose.check.yaml` nennt denselben Digest; ein Test hält beide gleich.

### 2.2 Statische Dateien: Image-Mount (Weg aus M6-03 §1.2)

| Weg | für | gegen |
|---|---|---|
| **Image-Mount** (`type: image`, `source: ${EARTHX_IMAGE_FRONTEND}`, `subpath: srv`) **(gewählt)** | Caddy bleibt das offizielle Image per Digest; das Frontend-Image aus M6-03 wird unverändert genutzt, M6-07 baut es ohnehin; ein neuer Digest ändert die Konfiguration, also legt `up -d` den Proxy neu an [A] | braucht Docker Engine ≥ 28.1 [S, M6-03]; `setup.sh` installiert die aktuelle Fassung aus dem Repo des Herstellers |
| eigenes Proxy-Image (`FROM caddy`, `COPY --from=<frontend>`) | eine Einheit, läuft überall | vierte Bau-Stufe in M6-07; jede Frontend-Änderung baut den Proxy neu, jedes Caddy-Update das Frontend |
| Volume, das ein Einmal-Container füllt | ohne neue Docker-Funktion | alte Dateien bleiben liegen; Reihenfolge beim Deploy; Zustand außerhalb des Images |

Geprüft [M]: `docker compose config` mit der Überlagerung zeigt den Mount; ein `run --rm --no-deps proxy` mit einem Wegwerf-Image sieht `/srv/index.html`; Compose zieht das Image des Mounts beim Anlegen des Containers selbst.

### 2.3 Pfade

| an | Pfade (je mit Unterpfaden, außer den Dateien) |
|---|---|
| `api` | `/stac`, `/coverage`, `/aoi`, `/geocode`, `/catalogue`, `/listed`, `/processing`, `/datasets`, `/sitemap.xml`, `/sitemaps`, `/robots.txt`, dazu `/health` |
| `tiler` | `/collections`, `/results`, `/colormaps` |
| Dateien | alles Übrige aus `/srv`; ein unbekannter Pfad ist `404` |

- Vite liest einen Schlüssel als Präfix. Der Proxy schreibt dafür `/x /x/*`; nur Dateinamen (`/sitemap.xml`, `/robots.txt`) stehen allein. `/listed` (A3) ist schon in `vite.config.ts` und damit auch hier.
- **Kein Rückfall auf `index.html`:** Die App hat keine eigenen Pfade; Permalink und Datensatz stehen in der Query (`?p=`, `?dataset=`) [P, `permalink.ts`, `datasetLink.ts`].
- **Cache:** `/assets/*` (Name mit Inhalts-Hash) `public, max-age=31536000, immutable`; alles andere aus `/srv` `no-cache`, damit ein Deploy sofort beim Browser ankommt.
- `/health` ist der Check für M6-09 und das einzige außerhalb der Sperre; er prüft Proxy, TLS und `api`.

### 2.4 TLS

- **CA:** `acme_ca {$EARTHX_ACME_CA}`, Pflichtvariable ohne Vorgabe. Damit nur Let's Encrypt (passend zum CAA-Eintrag, §6.1); Caddy fiele sonst auf ZeroSSL zurück [S]. Staging zuerst (§6.2).
- **Prüfung:** HTTP-01 über 80 und TLS-ALPN-01 über 443; beide Ports sind in der Firewall des Rechners und in Robot offen (M6-05 §3.3, §3.5). Caddy beantwortet die Prüfungen vor den Routen, die Sperre stört nicht [S].
- **Keine E-Mail im ACME-Konto:** Let's Encrypt verschickt seit 2025 keine Ablauf-Mails mehr [S]; den Ablauf überwacht M6-09. So steht keine Adresse einer Person in der Konfiguration.
- **Laufzeit:** Caddy erneuert automatisch, wenn ein Drittel der Laufzeit übrig ist [S]; die kürzeren Laufzeiten ab 2027 (64, dann 45 Tage, M6-Plan §4.7) brauchen nichts weiter.
- **Daten:** `proxy-data:/data` (Zertifikate, Konto). Geht das Volume verloren, holt Caddy alles neu, was gegen die Grenzen zählt (§6.3); darum ein benanntes Volume, nie `down -v`.

### 2.5 Kopfzeilen

| Kopf | Wert | Grund |
|---|---|---|
| `Strict-Transport-Security` | `max-age=31536000` | ein Jahr; ohne `includeSubDomains` und `preload`: keine Subdomains geplant (`adr/0042` §7.2), die Preload-Liste ist kaum rücknehmbar [A] |
| `X-Content-Type-Options` | `nosniff` | |
| `Referrer-Policy` | `strict-origin-when-cross-origin` | Basiskarten und S3 sehen nur den Ursprung, nie Permalink oder Query |
| `Content-Security-Policy-Report-Only` | siehe unten | erzwungen erst mit `adr/0034` §9 T3 vor dem ersten Key (M5-45) |
| `Server` | entfernt | |

Alle Kopfzeilen werden beim Schreiben der Antwort gesetzt (`defer`): Ein Kopf gleichen Namens von `api` oder `tiler` wird ersetzt, nicht verdoppelt. Ohne `defer` kam `X-Content-Type-Options` doppelt an [M, §4].

**CSP (nur berichtend):** `default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:` + Basiskarten; `connect-src 'self'` + Basiskarten + `S3_PUBLIC_ENDPOINT`; `font-src 'self'; worker-src 'self' blob:; frame-src 'self' blob:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'`.

- Basiskarten: `server.arcgisonline.com` (Esri) und `tiles.openfreemap.org` aus `frontend/src/basemaps.ts` [P].
- **Erwartete Berichte:** „Download full scenes“ (NM4-33) holt Dateien direkt bei den Quellen (`fetch` im Service Worker, `iframe` für große Dateien) [P, `originalsZip.ts`, `originalsRun.ts`]. Diese Hosts stehen nicht in der Liste. Ob T3 sie aufzählt, aus dem Katalog erzeugt oder anders löst, entscheidet T3; bis dahin melden die Berichte, welche Hosts es sind. `style-src` ohne `'unsafe-inline'` ist Absicht: Die Berichte zeigen, ob MapLibre oder React Inline-Styles brauchen.
- Wohin die Berichte gehen: L3 (§7).

### 2.6 Kompression

`encode zstd gzip` mit Caddys Liste komprimierbarer Typen (Text, JSON, JavaScript, SVG u. a.) und Mindestgröße [S]. Kacheln (PNG, JPEG, WebP) stehen nicht in der Liste und gehen unverändert durch; `Cache-Control` und `ETag` des `tiler` kommen so an, wie er sie setzt [M, §4]. Bei komprimiertem JSON des `tiler` (z. B. `/colormaps`) hängt Caddy an das `ETag` ein Kürzel der Kodierung; das verlangt HTTP für eine andere Darstellung [S].

### 2.7 Zugangssperre (F6 = 1)

- `@locked not path /health` mit `basic_auth @locked { import /run/secrets/proxy-basic-auth }`. Die Datei hat eine Zeile `<benutzer> <bcrypt-hash>`; Compose bindet sie als Secret `proxy-basic-auth` aus `${EARTHX_SECRETS_DIR}/proxy/basic_auth` ein (Schema von M6-03).
- **Fehlt die Datei, startet Caddy nicht** (geschlossen statt offen).
- Caddy merkt sich geprüfte Hashes (`hash_cache` in der übersetzten Konfiguration [M]); bcrypt läuft also nicht für jede Kachel neu.
- Den Benutzernamen schreibt Caddy als `user_id` ins Log.
- Aufheben mit M6-12: Matcher und Block entfernen, Secret aus `compose.prod.yaml`, Test `test_everything_but_the_health_check_is_locked` umdrehen (§8).

### 2.8 Öffentliche Adressen

| Variable | Wert in `compose.prod.yaml` | wer liest sie |
|---|---|---|
| `EARTHX_DOMAIN` | `${EARTHX_DOMAIN:?…}`, z. B. `munin.earth` | `proxy` (Name der Site) |
| `EARTHX_PUBLIC_URL` | `https://${EARTHX_DOMAIN:?…}` | `api`: Sitemap, `robots.txt`, Seiten der Datensätze (M5-25) |
| `EARTHX_TILER_URL` | dieselbe Adresse | `api`: Link `tiles` im Ergebnis-Dokument; der Proxy gibt `/results` an den `tiler` |
| `S3_PUBLIC_ENDPOINT` | `https://fsn1.your-objectstorage.com` (M6-03, unverändert) | `api`, `tiler`, `worker` zum Signieren; `proxy` für die CSP |

- Ein Wert mit Schema (`https://…`) ergäbe `https://https://…`. `api` startet dann nicht und nennt `EARTHX_PUBLIC_URL` (`resolve_public_base`, M5-25 §4.1) [P]. Ein leerer Wert bricht schon jeden Compose-Befehl ab [M].
- Der `tiler` hat keine eigene Adresse mehr: Ein Ursprung, wie im Entwicklungsserver.

### 2.9 Logs (F10 = 1)

- **Access-Log** in `proxy-logs:/var/log/caddy/access.log`. `request>remote_ip` und `request>client_ip` auf /24 bzw. /48 gekürzt; `remote_port`, Kopfzeilen der Anfrage und der Antwort gelöscht; Query durch `?` ersetzt (AOIs, Suchbegriffe, `CLAUDE.md`). `/health` wird nicht geloggt.
- **Frist:** Die Datei rollt täglich (`roll_interval 24h`) und gerollte Dateien fallen nach 6 Tagen weg (`roll_keep_for 144h`). Keine Zeile ist älter als 7 Tage. Nur nach Größe rotieren hätte bei wenig Verkehr ältere Zeilen behalten.
- **Fehler-Log:** Caddy schreibt eine gescheiterte Anfrage (z. B. `502`, wenn `api` fehlt) mit der ganzen Anfrage in sein Standard-Log, also volle IP, Query und Kopfzeilen [M]. Derselbe Filter (`(redacted)`) gilt deshalb auch für `log default`. Dieses Log geht auf stderr und rotiert mit Docker (`local`, 20 MB × 5, M6-03); die 14 Tage für übrige Logs regelt M6-09.
- Ausgehende Anfragen des Proxys gibt es nur zu Let's Encrypt (ACME). Das ist Betrieb, kein Datenzugriff der Plattform, und kein Fall für `gateway` (B8). Kommt mit F16 ein Egress-Filter, braucht der Proxy die Hosts von Let's Encrypt [A].

### 2.10 Speicher

`proxy` mit 512 MB und 2 CPUs. Der Test der Speichersumme zählt ihn jetzt mit: 50 GB Langläufer + 0,5 GB Proxy + 4 GB größter Schritt bleiben unter 56 GB (M6-03 §2.3).

### 2.11 IPv6 (L2 = 1)

**Netz:** `edge` mit `enable_ipv6: true` (IPv4 und IPv6), nur der Proxy hängt daran, mit `gw_priority: 1` als Gateway. `api` und `tiler` erreicht er über `default`, das wie alle anderen Dienste nur IPv4 hat. So nimmt Docker IPv6-Besucher per `ip6tables` (DNAT) an statt über den `docker-proxy`, und Caddy sieht die Adresse des Besuchers [S, Docker-Doku „Packet filtering and firewalls“, „IPv6“]. Ausgehend nutzt nur der Proxy IPv6 (ACME); der Harvest bleibt bei IPv4 (M6-Plan §4.6).

**Daemon:** Ein IPv6-Netz in Compose braucht kein `"ipv6": true` (das gilt nur für das Standard-Bridge-Netz) [S]. Ohne Subnetz-Angabe vergibt Docker ein ULA-/64 [S]. Es braucht `ip6tables`, seit Docker 27 die Vorgabe [S]; `setup.sh` setzt es jetzt ausdrücklich in `daemon.json`, damit eine geänderte Vorgabe nicht still die IPv6-Kette abschaltet. `docker-user.sh` bricht ohnehin ab, wenn `ip6tables` keinen Sprung nach `DOCKER-USER` hat (M6-05 §3.4). `gw_priority` braucht Docker Engine 28, der Image-Mount 28.1 [S]. Die aktuelle Fassung aus dem Repo des Herstellers hat beides.

**Folge für den Server:** Mit `ip6tables` setzt Docker `net.ipv6.conf.all.forwarding=1`. Dann nimmt Linux auf Schnittstellen mit `accept_ra=1` keine Router Advertisements mehr an [S]. Hetzner konfiguriert IPv6 auf dedizierten Servern statisch mit Gateway `fe80::1` [S], die Standardroute bleibt also. Der Prüfschritt §6.6 prüft sie trotzdem.

**Sperre der Container über IPv6 (Bedingung zu L2):** M6-05 sperrte für IPv6 `::/127`, `::ffff:0:0/96`, `fc00::/7`, `fe80::/10` und `ff00::/8`. Gegenüber der IPv4-Liste fehlten:

| neu gesperrt | Gegenstück in IPv4 bzw. Grund |
|---|---|
| `::/96` (statt `::/127`) | `0.0.0.0/8`, `127.0.0.0/8`: `::`, `::1` und die alte IPv4-kompatible Form `::a.b.c.d` |
| `64:ff9b::/96`, `64:ff9b:1::/48` | NAT64: hinter einem NAT64 erreicht `64:ff9b::a00:1` die Adresse `10.0.0.1` |
| `2002::/16` | 6to4 trägt eine IPv4-Adresse, auch eine private |
| `2001::/23` | `192.0.0.0/24`, `198.18.0.0/15`: IETF-Protokollzuweisungen mit Teredo (`2001::/32`) und Benchmarking (`2001:2::/48`) |
| `100::/64` | Discard-only (RFC 6666) |
| `fec0::/10` | altes Site-Local (RFC 3879), wie `240.0.0.0/4` reserviert |

Ein Test schreibt jede gesperrte IPv4-Adresse in ihre IPv6-Formen (kompatibel, mapped, NAT64, 6to4) und verlangt, dass jede gesperrt ist. Öffentlich sind nur zwei der neuen Netze nach Pythons `is_global`: `64:ff9b::/96` und `fec0::/10`. Beide stehen mit Grund als Ausnahme im Test. Der Namespace-Test aus M6-05 lädt die Regeln mit `ip6tables` [M]. Die Firewall des Rechners (`host.nft`) war schon für beide Familien gleich: eingehend 22, 80, 443, ICMPv6, `lo`.

## 3. Tests

`backend/tests/compose/test_proxy.py` liest Caddyfile, `compose.prod.yaml`, `compose.check.yaml` und `vite.config.ts` als Text bzw. YAML.

| Test | Fehlerfall, den er fängt |
|---|---|
| Pfade von `@api`/`@tiler` = Schlüssel von `proxy` in `vite.config.ts`, mit Ziel | neue Route der A-Reihe (A3 Kartenbild, A4 MVT) ohne Proxy-Regel; Route beim falschen Prozess |
| Gegenproben: neue Route, verschobene Route, Schlüssel ohne lesbares Ziel, Präfix ohne `/*` | der Vergleich überspringt still, was er nicht lesen kann |
| M5-25-Seiten gehen an `api`; außer den Pfaden nur `/health` und die Dateien; kein Rückfall auf `index.html` | Seiten für Suchmaschinen landen bei den Dateien |
| Kacheln unverändert durchgereicht | Cache-Kopf des `tiler` überschrieben |
| CA aus `EARTHX_ACME_CA`, Site `{$EARTHX_DOMAIN}`, kein `tls internal`/`auto_https` | lokales Zertifikat in Produktion; Domain im Repo |
| keine IP, kein bcrypt-Hash, nur die drei Variablen | Secret oder Adresse in der Datei |
| Kopfzeilen, `defer`, CSP nur berichtend und ohne `*`, `https:`, `'unsafe-eval'` | erzwungene CSP vor T3; doppelte Köpfe |
| Sperre: alles außer `/health`, Hash nur per `import` | Loch in der Sperre |
| Access-Log: Intervall + Frist ≤ 7 Tage; `/health` nicht geloggt | Frist überschritten |
| beide Logs: gekürzte IP, ohne Query und Kopfzeilen | volle IP im Fehler-Log |
| nur `proxy` veröffentlicht Ports, genau 80, 443, 443/udp | offener Port eines anderen Dienstes |
| Caddy per Digest, Image-Mount aus `EARTHX_IMAGE_FRONTEND`, benannte Volumes, Secret unter `EARTHX_SECRETS_DIR` | Zertifikate auf anonymem Volume; Hash im Repo |
| `EARTHX_PUBLIC_URL` = `EARTHX_TILER_URL` aus `EARTHX_DOMAIN`; CSP-Endpunkt = Signier-Endpunkt | Links auf eine andere Adresse als der Proxy |
| `compose.check.yaml`: gleiches Image, eigenes Projekt, `network_mode: none`, keine Ports | Prüfung trifft den Stack oder das Netz |

Angepasst: `test_compose_prod.py` (`OWN_SERVICES = {"proxy"}`, Secret `proxy-basic-auth`, Proxy in der Speichersumme); `test_deploy_setup.py` erlaubt unter `deploy/` jetzt auch `localhost`, den Staging-Endpunkt von Let's Encrypt und den Endpunkt von Hetzner (öffentlich, keine Adresse von uns).

## 4. In der Sitzung geprüft [M]

- **`check.sh`** über `docker compose -f deploy/proxy/compose.check.yaml run --rm --no-deps check` (Docker 29.9.3, Compose v5.7.1): 37 Prüfungen `ok`. Geprüft wird: Sperre, alle Pfade an ihren Stand-in, Dateien, Kopfzeilen auf Seite, `api` und `tiler`, Kachel-Kopfzeilen, Kompression, Umleitung von HTTP, beide Logs.
- **Gegenproben** (Caddyfile je an einer Stelle verändert, je die passenden Zeilen `FEHLER`): ohne IP-Kürzung, ohne Filter der Query, ohne Ausnahme `/health`, ohne `encode`, ohne HSTS, ohne `defer` und `-Server` (doppelter `nosniff`), ohne `log default` (volle Anfrage im Fehler-Log).
- **pytest:** `test_proxy.py`, `test_compose_prod.py`, `test_deploy_setup.py` grün. Gegenproben je ein Test rot: `/listed` fehlt im Proxy; neue Route `/mvt` in `vite.config.ts`; Frist 8 Tage; CSP erzwungen; Loch in der Sperre; Port im `harvester` (zwei Tests); volle IP; Hash in der Datei.
- **Überlagerung:** `docker compose … --profile '*' config` mit Platzhaltern: nur `proxy` hat Ports, Image-Mount wie oben, `EARTHX_PUBLIC_URL`/`EARTHX_TILER_URL` = `https://<domain>`; ohne `EARTHX_DOMAIN` bricht der Befehl ab und nennt die Variable. `run --rm --no-deps proxy` mit Wegwerf-Image und Secret: Dateien aus dem Image, `/health` ohne Anmeldung (`502` ohne `api`), `/` mit `401`, Log gekürzt.
- shellcheck 0.11.0 für `check.sh`: keine Funde.

- **L2:** `docker compose … config` nimmt `edge` mit `enable_ipv6` und `gw_priority` an; die IPv6-Sperrliste lädt im Netz-Namespace mit `ip6tables`; Gegenproben (NAT64 bzw. 6to4 aus der Liste genommen): je zwei Tests rot.

**Nicht geprüft:** Zertifikat von Let's Encrypt (braucht Domain und Server), IPv6 und das Netz `edge` selbst (Kernel der Sitzung ohne IPv6), HTTP/3, ein echtes Frontend-Image (M6-03 PR 2 hat es gebaut), Hetzner Object Storage.

## 5. Lokale Prüfung (Otto)

Der Block startet einen einzigen Wegwerf-Container (`run --rm --no-deps`) in einem eigenen Compose-Projekt `earthx-proxy-check`, ohne Netz und ohne Ports. Er fasst den lokalen Stack und die Datenbank nicht an und schreibt nur nach `$out`. Er braucht nur Docker; beim ersten Mal lädt Docker das Caddy-Image (rund 20 MB).

Eine lokale Prüfung **mit** echtem Stack (Proxy vor Ottos `api` und `tiler` über `https://localhost`) ginge nur mit einem dauerhaft laufenden Proxy, also `up` oder `run` mit veröffentlichten Ports und Warten. Das erlauben die Regeln nicht. Den Durchlauf mit echtem Stack macht der Go-Live (§6.5); den Gleichlauf der Pfade sichert der Test.

Aufruf im Repo:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 485 -Name m6-04-proxy
```

<!-- local-check:m6-04-proxy -->
```powershell
# M6-04 (Plan 5): die Caddyfile des Branches mit Caddy gegen Stand-ins, ohne Domain, Server und Stack.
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

**Ergebnis bei Otto (01.12.2026, Stand `0c7291e`):** 37 × `ok`, `alles ok`, zurück auf `main`. Seitdem ändert der PR nur das Netz `edge` und die IPv6-Sperre, nicht Caddyfile oder `check.sh`; der Block muss nicht erneut laufen.

Erwartet: 37 Zeilen `ok`, zuletzt `alles ok`. Die Ausgabe liegt danach in `..\earthx-ausgaben\485-m6-04-proxy\proxy-check.txt` und enthält keine Adressen (die Stand-ins liegen auf Loopback im Container).

## 6. Für die Go-Live-Anleitung (M6-13)

**Vermerk M6-13a (03.12.2026):** zusammengeführt in `docs/go-live.md`; dort gelten Reihenfolge und Nummern (Zuordnung in deren Spalte „Quelle“, Abweichungen in deren §6). Schritt 5 (`EARTHX_IMAGE_FRONTEND` in `.env`) und 6 (`up -d proxy` vor dem ersten Deploy) sind überholt: Images kommen aus `current.env`, das Staging-Zertifikat entsteht mit dem ersten Deploy.

In Reihenfolge, nach M6-05 §8 (Server eingerichtet und von außen geprüft) und vor bzw. mit dem ersten Deploy aus M6-07. Dauer geschätzt [A], ohne Wartezeiten. Aktive Arbeit zusammen rund **1,75 Stunden**. Der Name steht hier als Beispiel; auf dem Server kommt er nur in `.env`.

### 6.1 DNS-Einträge (Porkbun)

| Eintrag | Wert | Zweck |
|---|---|---|
| `A` `munin.earth` | IPv4 des Servers | Proxy, ACME |
| `AAAA` `munin.earth` | IPv6 des Servers | L2 = 1; ein `AAAA`, das nicht antwortet, lässt Let's Encrypt scheitern, weil es IPv6 bevorzugt [S]; darum §6.6 vor Schritt 8 |
| `CAA` `munin.earth` | `0 issue "letsencrypt.org"` | nur Let's Encrypt darf ausstellen |
| `CAA` `munin.earth` | `0 issuewild ";"` | keine Wildcard-Zertifikate |
| kein `www` | — | L4 = 1 |

TTL anfangs 300 s. Reverse-DNS und weitere Einträge: M6-05 §6.3 und M6-11. Später möglich: CAA mit `accounturi` auf das ACME-Konto von Caddy (RFC 8657); das Konto gibt es erst nach dem ersten Zertifikat [S].

### 6.2 Reihenfolge

| # | Schritt | Wie | Dauer |
|---|---|---|---|
| 1 | **Firewall prüfen:** `local-check` `m6-05-von-aussen` (M6-05 §5.5) zeigt 80/443 `abgewiesen` (offen, aber noch niemand lauscht); Robot-Regeln 3–5 (M6-05 §3.5) aktiv | Ottos Rechner | 10 min |
| 2 | **DNS:** Einträge aus §6.1 bei Porkbun anlegen | Porkbun | 10 min |
| 3 | **DNS prüfen** auf dem Server, gegen zwei öffentliche Resolver: `dig +short A munin.earth @1.1.1.1`, dasselbe mit `@9.9.9.9`, für `CAA`, und `dig +dnssec munin.earth @1.1.1.1` mit Flag `ad` (DNSSEC gültig; Let's Encrypt prüft DNSSEC, ein Fehler dort lässt die Ausstellung scheitern [S]) | Server | 5 min + bis zur TTL warten |
| 4 | **Hash der Sperre:** `docker run --rm -it caddy:2.11.9-alpine@sha256:003a…36f0 caddy hash-password` (fragt das Passwort zweimal ab, nie im Befehl). Die Zeile `<benutzer> <hash>` nach `$EARTHX_SECRETS_DIR/proxy/basic_auth` schreiben, Rechte 0600 (M6-06) | Server | 5 min |
| 5 | **`.env`:** `EARTHX_DOMAIN=munin.earth`, `EARTHX_ACME_CA=https://acme-staging-v02.api.letsencrypt.org/directory`, `EARTHX_IMAGE_FRONTEND=<Referenz mit Digest>` (M6-07) | Server | 2 min |
| 6 | **Erster Start mit Staging:** mit dem ersten Deploy (M6-07) oder `docker compose -f docker-compose.yml -f compose.prod.yaml up -d proxy`. Im Log `certificate obtained successfully` mit dem Aussteller von Staging: `docker compose … logs proxy \| grep -i certificate` | Server | 5 min |
| 6a | **IPv6 prüfen** (§6.6, Teil „Server“): Netz `edge`, Standardroute, Sperre der Container über IPv6 | Server | 10 min |
| 7 | **Staging prüfen:** `curl -sk -o /dev/null -w '%{http_code}\n' https://munin.earth/health` → `200`; `curl -skv https://munin.earth/ 2>&1 \| grep -i issuer` → Aussteller mit `(STAGING)`; `curl -sI http://munin.earth/` → `308` auf `https://` | Server oder Ottos Rechner | 5 min |
| 8 | **Produktion:** `EARTHX_ACME_CA=https://acme-v02.api.letsencrypt.org/directory`, dann `up -d proxy` (neuer Container, neues Zertifikat) | Server | 5 min |
| 9 | **Zertifikat prüfen:** `curl -sv https://munin.earth/health 2>&1 \| grep -Ei 'issuer\|expire'` ohne `-k` → Let's Encrypt, Ablauf in rund 90 (ab 2027: 64) Tagen; im Browser ohne Warnung | Ottos Rechner | 5 min |
| 10 | **Von außen:** `m6-05-von-aussen` erneut, 80/443 jetzt `offen` | Ottos Rechner | 10 min |
| 11 | **Kopfzeilen und Sperre** am echten Stack (§6.5) | Server | 10 min |
| 11a | **Besucher über IPv6** (§6.6, Teil „von außen“) | Handy, Server | 5 min |
| 12 | **Signierte Links** (§6.4), sobald Bucket (M6-06) und `worker` laufen | Browser | 15 min |
| 13 | Rückmeldung: Ausgaben ohne Adressen und ohne Hash an die Sitzung von M6-13 | — | 5 min |

**Wenn es hakt:** `docker compose … logs proxy`. Häufig: DNS noch nicht verteilt, Port 80 zu, `AAAA` ohne IPv6, CAA ohne `letsencrypt.org`, fehlende Datei der Sperre (Caddy startet dann nicht). Nach einem Fehlschlag gegen Produktion versucht Caddy es von sich aus zuerst wieder gegen Staging [S].

### 6.3 Grenzen von Let's Encrypt [S, Stand der Doku 2025]

- 50 Zertifikate je registrierter Domain und Woche;
- 5 Zertifikate mit genau derselben Namensmenge je Woche;
- 5 gescheiterte Prüfungen je Name, Konto und Stunde;
- 300 neue Bestellungen je Konto in 3 Stunden.

Staging hat viel höhere Grenzen und eine nicht vertrauenswürdige Kette. Darum zuerst Staging, bis Schritt 7 grün ist. Kritisch ist nur die Regel „5 je Woche“: Jeder Verlust von `proxy-data` (z. B. `down -v`, neuer Server ohne Kopie des Volumes) kostet ein Zertifikat. Bei einem Umzug das Volume mitnehmen oder vorher den Zähler bedenken.

### 6.4 Prüfschritt: signierte Ergebnis-Links im Browser (`adr/0015` §6.3)

**Erwartung [A]:** Es funktioniert ohne Änderung.

- Signiert wird für `S3_PUBLIC_ENDPOINT`, also den Endpunkt, den der Browser erreicht.
- `/processing/jobs/{id}/results/{name}` antwortet mit `303` auf die signierte URL (15 min gültig) [P, `processing_route.py`]. Der Browser folgt als Navigation: kein CORS, keine CSP-Prüfung.
- Die Basic Auth gehört zu unserem Ursprung; der Browser schickt sie nicht an den S3-Host.
- `Referrer-Policy` gibt höchstens den Ursprung weiter.

**Voraussetzungen:** Bucket und Schlüssel (M6-06), Lebenszyklus geprüft (M6-03 §4.3), Stack aus M6-07, ein Job (nur Otto, F6).

**Schritte**, im Browser mit Entwicklerwerkzeugen, Reiter Netzwerk:

1. Einen kleinen Job starten und warten, bis er fertig ist.
2. Eine Ergebnisdatei herunterladen.
3. Erwartet:
   - `/processing/jobs/…/results/…` mit `303`;
   - `Location` auf `https://fsn1.your-objectstorage.com/<bucket>/results/…` (Pfad-Stil);
   - die Folgeanfrage mit `200` und `Content-Disposition` mit dem Dateinamen aus `adr/0015` §6.5;
   - die Datei liegt mit diesem Namen im Download-Ordner;
   - die Folgeanfrage trägt keinen Kopf `Authorization`;
   - die Konsole zeigt dafür keinen CSP-Bericht.
4. Dieselbe `Location` nach 16 Minuten erneut öffnen. Erwartet: `403` (AWS-Verhalten; Garage antwortet `400`, `adr/0015` §6.6).

**Abweichungen:**

- Dateiname fehlt (Hetzner übernimmt `response-content-disposition` nicht): als Befund an `objectstore`, eigener Auftrag.
- `SignatureDoesNotMatch`: Pfad- gegen virtuellen Stil prüfen (M6-03 §4.3, Schritt 4).
- Antwort `400` statt `403` nach Ablauf: nur notieren.

Nichts davon ändert den Proxy.

### 6.5 Prüfschritt: Kopfzeilen und Sperre am echten Stack

Auf dem Server, mit dem Passwort aus Schritt 4 in einer Datei für curl (`-K`, nie im Befehl):

- `/health` ohne Anmeldung: `200`, Kopf `Strict-Transport-Security`;
- `/` ohne Anmeldung: `401`;
- `/` mit Anmeldung: `200`, `Content-Security-Policy-Report-Only`, `nosniff`, `Cache-Control: no-cache`;
- `/stac` mit Anmeldung: `200` JSON, `Content-Encoding: zstd` oder `gzip` bei `Accept-Encoding`;
- eine Kachel aus `/collections/…`: `Cache-Control` wie vom `tiler` (zum Vergleich direkt im Container: `docker compose exec tiler curl -sI …`);
- `/sitemap.xml` und `/robots.txt` ohne Anmeldung: `401` (L1 = 1);
- `docker compose … exec proxy tail -n 3 /var/log/caddy/access.log`: Adresse endet auf `.0` bzw. ist ein /48, Pfade ohne Query.

Rückmeldung nur mit Statuscodes und Kopfnamen, ohne Adressen.

### 6.6 Prüfschritt: IPv6 (L2 = 1)

**Server**, nach Schritt 6 (Proxy läuft), als Admin im Ordner `/srv/earthx/betrieb`. Wie M6-05 §5.3 zählt „abgewiesen“ nur, wenn der Zähler der IPv6-Sperre steigt; ein Fehlschlag von `wget` allein beweist nichts.

```bash
(
cd /srv/earthx/betrieb || exit 1
ok() { echo "ok      $*"; }; bad() { echo "FEHLER  $*"; }
img=busybox:1.37
dc() { sudo docker compose -f docker-compose.yml -f compose.prod.yaml "$@"; }
v=$(sudo docker version --format '{{.Server.Version}}')
[ "$(printf '28.1\n%s\n' "$v" | sort -V | head -n1)" = 28.1 ] && ok "Docker $v (gw_priority, Image-Mount)" || bad "Docker $v aelter als 28.1"
sudo grep -q '"ip6tables": true' /etc/docker/daemon.json && ok "daemon.json: ip6tables" || bad "daemon.json ohne ip6tables"
[ "$(sudo docker network inspect earthx_edge --format '{{.EnableIPv6}}')" = true ] \
  && sudo docker network inspect earthx_edge --format '{{range .IPAM.Config}}{{.Subnet}} {{end}}' | grep -q ':' \
  && ok "earthx_edge mit IPv6-Subnetz" || bad "earthx_edge ohne IPv6"
ip -6 route show default | grep -q . && ok "IPv6-Standardroute des Servers da" || bad "IPv6-Standardroute fehlt (Router Advertisements, §2.11)"
dc exec -T proxy ip -6 route show default | grep -q . && ok "Proxy hat ein IPv6-Gateway" || bad "Proxy ohne IPv6-Gateway (gw_priority?)"
blocked() { sudo ip6tables -L EARTHX-BLOCKED -v -n -x | awk '/REJECT/ { print $1 }'; }
sudo docker pull -q "$img" >/dev/null
for t in fd00:ec2::254 fd12:3456::1 64:ff9b::a00:1 64:ff9b:1::a00:1 2002:a00:1::1 2001::1 2001:2::1 100::1 fec0::1; do
  before=$(blocked)
  sudo docker run --rm --network earthx_edge "$img" wget -q -T 5 -O /dev/null "http://[$t]/" >/dev/null 2>&1
  [ "$(blocked)" -gt "$before" ] && ok "edge -> $t von der Sperre abgewiesen" || bad "edge -> $t nicht von der Sperre abgewiesen"
done
sudo docker run --rm --network earthx_edge "$img" ping -6 -c 1 -W 5 one.one.one.one >/dev/null 2>&1 \
  && ok "oeffentlicher Host ueber IPv6 erreichbar" || bad "kein IPv6 nach aussen"
)
```

Erwartet: nur `ok`. Bei „IPv6-Standardroute fehlt“: `accept_ra=2` für die Schnittstelle setzen oder die Route statisch eintragen, als Nachtrag zu `setup.sh`. Erst danach `AAAA` behalten; sonst den Eintrag löschen, bis es behoben ist (Schritt 8 braucht ein funktionierendes `AAAA`).

**Von außen**, nach Schritt 9: mit einem Gerät mit IPv6 (Handy im Mobilfunknetz, WLAN aus) `https://munin.earth/` öffnen; die Anmeldung erscheint. Dann auf dem Server:

```bash
cd /srv/earthx/betrieb && sudo docker compose -f docker-compose.yml -f compose.prod.yaml exec -T proxy \
  tail -n 200 /var/log/caddy/access.log | grep -o '"remote_ip":"[^"]*"' | sort | uniq -c | sed -E 's/"remote_ip":"([0-9]+)\.[^"]*"/v4 \1.x/; s/"remote_ip":"([0-9a-f]+):[^"]*"/v6 \1:x/'
```

Erwartet: mindestens eine Zeile `v6 …` (ein /48 des Besuchers). Steht dort nur `v4 172.x` (Docker-Gateway), kommt IPv6 noch über den `docker-proxy`; dann ist `edge` nicht das Gateway des Proxys. Die Ausgabe zeigt nur den ersten Block jeder Adresse; zurück an die Sitzung nur „v6 ja/nein“.

## 7. Fragen an Otto (beantwortet, §7a)

**L1 — `robots.txt` und Sitemap während der Sperre?** Heute steht alles außer `/health` hinter der Sperre, also auch `/robots.txt` und `/sitemap.xml` (`401`).
1. **So lassen (Empfehlung):** Crawler bekommen `401` und nehmen nichts in den Index. Bei `401` auf `robots.txt` gilt die Seite für Google als ohne Regeln; jede Seite antwortet aber `401` und kommt nicht in den Index [S]. Mit M6-12 fällt nur die Sperre weg, sonst nichts zu ändern.
2. Der Proxy liefert während der Sperre selbst `robots.txt` mit `Disallow: /`; die Sitemap bleibt gesperrt. Crawler fragen gar nicht erst. Aber: Gesperrte URLs mit Links von außen können ohne Inhalt im Index landen [S], und die Regel muss mit M6-12 wieder heraus.
3. `robots.txt` und Sitemap offen aus `api`. Die Sitemap zeigt die Liste der Datensätze vor dem Start; Crawler laufen danach in `401`.

**L2 — Adresse der Besucher über IPv6?** Das Compose-Netz ist nur IPv4. Eine IPv6-Verbindung auf die veröffentlichten Ports nimmt dann der `docker-proxy` an und reicht sie über IPv4 weiter. Caddy sieht als Absender die Adresse des Docker-Gateways, nicht die des Besuchers [S, Docker-Doku „Packet filtering and firewalls“, A]. Folgen: Im Log stehen alle IPv6-Besucher als eine Adresse, und die Grenzen je IP aus M6-12 behandeln sie als einen. In der Sitzung nicht prüfbar (Kernel ohne IPv6).
1. **Eigenes Netz `edge` mit `enable_ipv6: true` nur für den Proxy** (Proxy in `edge` und `default`, die übrigen Dienste unverändert ohne IPv6), nachgetragen in diesem PR mit Test. Prüfschritt im Go-Live: Log zeigt ein /48 statt der Gateway-Adresse. Die Sperre privater Netze aus M6-05 (`fc00::/7`) betrifft das nicht: Ziel ist der Besucher, keine private Adresse [A]. **(Empfehlung)**
2. Bis M6-12 kein `AAAA`, nur IPv4; dann neu entscheiden.
3. Hinnehmen; Grenzen je IP in M6-12 nur für IPv4.

**L3 — Wohin gehen die CSP-Berichte?** Ohne `report-to` zeigt nur die Konsole des Browsers sie an.
1. **So lassen bis T3 (Empfehlung):** Otto sieht bei der Abnahme M6-13 und bei eigenen Tests in die Konsole; T3 (M5-45) entscheidet mit der erzwungenen CSP über einen Endpunkt.
2. Endpunkt `/csp-report` in `api`: braucht Code in `backend/` und eine Regel für die Daten der Berichte (URLs mit Query); eigener Auftrag.
3. Externer Dienst für Berichte: Daten der Besucher an Dritte, Prüfung in M6-14.

**L4 — `www.munin.earth`?** Heute gibt es keinen Eintrag; wer `www.` tippt, landet nirgends.
1. **Kein `www` (Empfehlung):** ein Ursprung ohne Subdomains (`adr/0042` §7.2); CAA und HSTS bleiben einfach.
2. `www` mit `CNAME` oder `A`/`AAAA` und dauerhafter Umleitung auf die Domain: zweiter Name im Zertifikat, eine Site-Regel mehr, Test anpassen.

## 7a. Antworten Otto (01.12.2026)

- **L1 = 1:** `robots.txt` und Sitemap bleiben hinter der Sperre (`401`); mit M6-12 fällt nur die Sperre.
- **L2 = 1 mit Bedingung:** Proxy auf dem Netz `edge` mit IPv6 als Gateway (§2.11). Bedingung: prüfen, ob `setup.sh` (nftables, `DOCKER-USER`) Container auch über IPv6 von privaten und lokalen Netzen fernhält und ob Docker für das IPv6-Netz etwas in der Daemon-Konfiguration braucht. Ergebnis: Die IPv6-Liste hatte Lücken gegenüber IPv4 (IPv6-Formen von IPv4-Adressen, IETF-Bereiche, Discard, Site-Local), jetzt ergänzt mit Test. Im Daemon setzt `setup.sh` `ip6tables` ausdrücklich. Prüfschritt §6.6.
- **L3 = 1:** CSP-Berichte nur in der Konsole des Browsers, bis T3 (M5-45) über einen Endpunkt entscheidet.
- **L4 = 1:** kein `www`.
- PR-Größe und Reihenfolge Plan/Code sind in Ordnung; nicht aufteilen.

## 8. Was an andere Aufgaben geht

| Punkt | Aufgabe |
|---|---|
| Hash der Sperre in `EARTHX_SECRETS_DIR/proxy/basic_auth` (0600) und in die Liste der Secrets und ins Notfallpaket | **M6-06** |
| `EARTHX_IMAGE_FRONTEND` bauen und per Digest pinnen; `docker compose … config` in CI mit Platzhaltern auch für `EARTHX_DOMAIN`, `EARTHX_ACME_CA` (M6-03 H4); `deploy/release.sh` setzt die Referenz | **M6-07** |
| Check von außen auf `/health`, Ablauf des Zertifikats (Let's Encrypt mailt nicht mehr); Größe von `proxy-logs` | **M6-09** |
| `/about/crawler` als statische Seite: entweder im Frontend-Image (Dateien) oder als eigene Route im Proxy; der Gleichlauf-Test zählt nur Routen an `api`/`tiler` | **M6-11** |
| Sperre aufheben (§2.7), Grenzen je IP (IPv6 je /64 oder /48 zählen, nicht je Adresse [A]); mit der Sperre fallen auch `401` auf `robots.txt` und Sitemap (L1 = 1) | **M6-12** |
| erzwungene CSP, Liste der Quell-Hosts für „Download full scenes“, Ziel der Berichte (L3) | **M5-45** (T3) |
| Go-Live-Schritte §6 in die Anleitung | **M6-13** |

## 9. Quellen

**Im Repo (P):** `adr/0042`; M6-Plan; `docs/plans/m6/m6-03-produktions-compose.md`; `docs/plans/m6/m6-05-server-einrichten.md`; `docs/plans/m5/m5-25-json-ld-sitemap.md`; `adr/0015` §6.3–§6.6; `adr/0034` §9; `frontend/vite.config.ts`; `frontend/src/basemaps.ts`, `permalink.ts`, `datasetLink.ts`, `originalsZip.ts`, `originalsRun.ts`; `backend/earthx/api/dependencies.py` (`resolve_public_base`), `processing_route.py` (`job_result`); `docker-compose.yml`; `deploy/setup.sh`.

**In der Sitzung (M):** Caddy 2.11.9 (`caddy adapt`, `caddy run`, `caddy respond`, `caddy hash-password`), Docker 29.9.3, Compose v5.7.1; Digest über `docker buildx imagetools inspect`.

**Vorwissen bzw. Doku, nicht aus der Sitzung geprüft (S):** Caddy-Doku zu `log` (Filter `ip_mask`, `regexp`, `roll_interval`), `basic_auth`, `encode`, `header` (`defer`), automatischem HTTPS und dem Rückfall auf Staging; Let's Encrypt zu Grenzen, Staging, DNSSEC, IPv6-Vorrang, Ende der Ablauf-Mails; RFC 8657 (CAA `accounturi`); Docker-Doku zu `type: image` (Engine 28.1) und zum `docker-proxy` bei IPv6; Google zu `401` und `robots.txt`.
