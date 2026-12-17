# M6-31 — Sofortstopp und Sperre eines Hosts oder Netzes

**Stand:** 16.12.2026, **Fassung 3: gebaut** nach den Antworten Ottos (§6a), Abweichungen in §6b. Fassung 1 war der Plan mit den Fragen (§6), Fassung 2 nahm die Antworten auf.
**Aufgabe:** M6-31, Auftrag Otto vom 16.12.2026 (Antwort F2 in `docs/plans/m6/m6-29-harvest-ohne-scan.md` §7a). **Stufe B**, ein Draft-PR auf einem `claude/`-Branch ([#555](https://github.com/oscipal/earthX/pull/555)); Vorschlag V8 aus M6-29 §4.

**Grundlage:** `docs/plans/m6/m6-29-harvest-ohne-scan.md` §1.1, §1.2, §4 (V8), §5, §7a (F5 = 1); `docs/betrieb.md` §11, §13, §14, §16; `docs/plans/m6/m6-11-ausgehende-ip.md` §9 (Zeile „Ein Schalter, der einen Host sofort von allen Abrufen ausnimmt“); Firewall-Ketten aus M6-17a (`EARTHX-AUTH`) und M6-17b (`EARTHX-SMTP`) mit ihren Tests; `docs/go-live.md` P6; `docs/lokale-pruefung.md`. Code gelesen [P]: `backend/earthx/gateway/` (`client.py`, `policy.py`, `checks.py`, `errors.py`, `__init__.py`), `backend/earthx/discovery/source_gateway.py` und seine Aufrufer (`harvest.py`, `health.py`, `materialize.py`, `linkcheck.py`, `display_run.py`, `propose.py`, `registers.py`), `backend/earthx/discovery/main.py` (Takt des `harvester`), `backend/earthx/catalog/hosts.py`, `backend/catalog/hosts.yaml`, `backend/catalog/blocked.yaml`, `backend/Dockerfile`, `compose.prod.yaml`, `deploy/harvest-cycle.sh`, `deploy/firewall/docker-user.sh`, `deploy/systemd/earthx-{docker-user,auth-egress,harvest}.*`, `deploy/monitoring/watch.sh`, `deploy/setup.sh`, `backend/tests/test_deploy_setup.py`.

**Grenzen:** keine IP, kein Hostname und keine Domain unseres Servers, kein Konto im Repo; Netze nur in einer Datei auf dem Server. Kein Zugriff auf eine Quelle (`adr/0002`). Keine Änderung an `.github/`, `CLAUDE.md`, `.claude/`. Die Firewall lässt sich erst am Server prüfen (§5).

**Belegstufen** wie in M6-29: **P** im Repo gelesen, **M** in der Sitzung gemessen, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Sofortstopp (V8 a):** eine Datei `/var/lib/earthx/stopp/harvest` auf dem Server, gesetzt und gelöst mit `sudo earthx-harvest stop|resume|status`. `harvest-cycle.sh` prüft sie vor jedem Schritt; `source_gateway` reicht dem `gateway` eine Prüfung, die vor jedem Versuch, nach jedem Warten und beim Lesen einer Antwort (höchstens einmal je Sekunde) greift. Gesetzt: neue Fehlerart `SourcesStopped`, kein Wiederholen, der Schritt endet mit eigenem Exit-Code, der Lauf mit `GESTOPPT`. Der `harvester` setzt seinen stündlichen Takt aus. Der Wächter warnt, solange der Schalter steht. Kacheln aus dem eigenen Speicher und alle Wege für Nutzer laufen weiter (F1).
2. **Hostsperre im Repo (V8 b1):** Liste `blocked` in `backend/catalog/hosts.yaml` (Hostnamen wie `address_separate`, Subdomains mit). Jede `Policy` übernimmt sie als Vorgabe, `inspect_url` lehnt solche Hosts ab, vor jeder Auflösung, für jeden Dienst und jeden Weg (eigener Client, GDAL, Weiterleitungen, `robots.txt`). Wirkt mit dem nächsten Release (F3).
3. **Netzsperre auf dem Server (V8 b2):** Datei `/etc/earthx/blocked-nets` (IPv4-Netze in CIDR, kein Secret), Kette `EARTHX-NETBLOCK` ganz oben in `DOCKER-USER` mit `REJECT` für alle Container. Gesetzt bei jedem Start von Docker wie die anderen Ketten, sofort mit `sudo earthx-block add|remove|list` (F4).
4. **Handbuch:** `docs/betrieb.md` §16 nimmt die neuen Befehle statt `systemctl`/`docker stop`/`iptables -I` von Hand; §14 bekommt die Zeile `GESTOPPT`; `docs/go-live.md` bekommt einen Schritt, der Schalter und Kette am Server prüft (§5).

## 1. Ist-Zustand [P]

### 1.1 Wo `gateway` heute prüft

| Stufe | Was | Stelle |
|---|---|---|
| ohne Netz | Schema `https`, Port 443, keine Zugangsdaten, keine IP-Literale, Host auf der Allowlist (exakt oder echte Subdomain), Länge | `policy.inspect_url`, `normalize_host`, `Policy.allows_host` |
| Auflösung | eine Auflösung, private Netze gesperrt, verbunden wird mit der ersten Adresse | `checks.check_url`, `resolver.py` |
| vor dem Abruf | `robots.txt` (wenn die Politik es verlangt), Plätze je Host und Adresse, Takt | `client._send`, `_check_robots`, `_place`, `_space` |
| je Versuch | bis 3 Versuche (`MAX_ATTEMPTS`), Pausen 0,5/1/2 s; Bericht an den Koordinator (Schutz je Host und Adresse) | `client._attempt`, `_report` |
| Lesen | Körper in Stücken unter der Grenze der Politik | `client._read`, `_stream`, `_head_of` |

- **Wer eine `Policy` baut:** 18 Stellen in 12 Dateien (`discovery` 7, `api` 2, `readers` 3); GDAL-Leser rufen `check_url` selbst (`readers/cog.py`, `zarr_reader.py`). Vorgaben, die überall gelten sollen, kommen schon heute aus der Umgebung des Prozesses als `default_factory` der `Policy` (`user_agent`, `log_paths`), nicht von jedem Aufrufer.
- **`source_gateway.open_source_gateway`** öffnet eine eigene Verbindung zu Postgres und gibt dem `Gateway` einen `PostgresHostCoordinator`. Es ist der Weg aller Abrufe von `discovery`: Ernte (`harvest.py`), Takt (`health.py`, `materialize.py`), Linkprüfung, Anzeige, Kandidaten, Register. Nicht darüber gehen `raster_trial_probe` (nur von Hand), `api`, `tiler` und `worker`.
- **Eine Sperre je Host für Abrufe gibt es nicht.** `backend/catalog/blocked.yaml` mit `scope: host` blendet gelistete Einträge aus (`adr/0033` §9), sperrt aber keinen Abruf; einziger Hebel heute ist ein Abstand bis 300 s in `hosts.yaml` (M6-11 §9).
- **Fehler in den Aufrufern:** In `discovery` fangen 12 Stellen `GatewayError` und rund 15 `Exception`, damit ein fremder Host einen Schritt nicht beendet. Eine neue Fehlerart als `GatewayError` würde dort als Fehler des Hosts gebucht (Linkprüfung: `UrlRejected` → `failed`/`bad_address`, `HostResting` → `unchecked`/`host_resting`; Takt: Eintrag gestört) statt den Schritt zu beenden.

### 1.2 Wie `harvest-cycle.sh` läuft

- Schritte nacheinander, jeder `docker compose run --rm --no-deps` mit den Images des Release: Takt, Aufräumen (GitHub), Ernte je Quelle, Lizenzen, Bericht, Linkprüfung, Anzeige, Kandidaten, Register, Freigabe, Laufdateien, dann Git, PR, Checks, Merge (`docs/betrieb.md` §14).
- Exit-Codes: 0 fertig, 1 Fehler, 2 falsche Argumente, 4 Sperre belegt (`SuccessExitStatus=4` in `earthx-harvest.service`). Ein Signal setzt `STOPPED=1`: kein neuer Container, kein Commit, kein Push; halbe Dateien im Klon räumt Otto von Hand.
- Herzschlag `harvest`: `start`, `ok`, `fail` (Periode 1 Tag, Schonfrist 10 h).
- **Kein Schalter.** Heute stoppt Otto nach §16 mit `systemctl disable --now` des Timers, `systemctl stop` der Unit, `docker stop` je Container von `compose run` und `dc stop harvester`.
- Der **`harvester`** (Dienst mit `restart: unless-stopped`) ruft stündlich `schedule.tick()` (Health-Check, fällige `materialize`) über `source_gateway`; `_pulse` fängt `Exception` und versucht es beim nächsten Puls.

### 1.3 Firewall-Ketten

- `deploy/firewall/docker-user.sh` schreibt bei jedem Start von Docker alle Ketten neu (`earthx-docker-user.service`, `PartOf=docker.service`), für IPv4 und IPv6. Reihenfolge in `DOCKER-USER`: `ESTABLISHED,RELATED` → `RETURN`; Netz `br-earthx-kc` → `EARTHX-AUTH`; TCP 587 aus allen Bridges → `EARTHX-SMTP`; aus allen Bridges → `EARTHX-EGRESS` (private Ziele → `EARTHX-BLOCKED`, `LOG` mit Grenze und `REJECT`), dann `RETURN`; von außen nur 80/443; sonst `DROP`.
- `--relay` (Timer alle 15 min) bringt nur die Freigaben in `EARTHX-AUTH` und `EARTHX-SMTP` auf den neuen Stand: neue zuerst, veraltete danach (`set_allows`), und schreibt die Statusdatei `/run/earthx-auth-egress`, die der Wächter liest. Keine Ausgabe nennt eine Adresse.
- Tests (`backend/tests/test_deploy_setup.py`): Quelltext-Prüfungen und echte Läufe in einem Netz-Namensraum (`unshare -rn`) mit nachgebautem Sprung von Docker; zweiter Lauf gibt dieselbe Kette.
- **Keine Netzsperre.** §16 Schritt 3 (Notbehelf F5 = 1): `iptables -I DOCKER-USER 1 … -j REJECT` von Hand, weg bei jedem Neustart von Docker oder von `earthx-docker-user`.

### 1.4 Wächter

`watch.sh` (alle 5 min, als `earthx`) meldet Befunde als `crit` oder `warn`, eine Zeile je Befund ohne Adresse (`scrub`); Dateien des Servers liest er direkt, die Ketten nicht (dafür die Statusdatei).

## 2. Vorschlag

### 2.1 Sofortstopp (V8 a)

| Teil | Vorschlag |
|---|---|
| Schalter | leere Datei `/var/lib/earthx/stopp/harvest`; Ordner von `setup.sh` (root, 0755). Kein Secret, kein Inhalt außer Zeit des Setzens im `mtime` |
| Befehl | `deploy/harvest-stop.sh` als `/usr/local/sbin/earthx-harvest` (`setup.sh`): `stop` legt die Datei an (atomar, nur root), `resume` entfernt sie, `status` sagt „gesetzt seit <UTC>“ oder „nicht gesetzt“ und zählt laufende Container von `compose run` der Harvest-Dienste. Exit 0/1/2; eine Zeile ins Journal (`earthx-harvest-stop`) |
| `harvest-cycle.sh` | prüft die Datei nach den Sperren und vor jedem Schritt (`step`, `lines`). Gesetzt: kein neuer Container, letzte Zeile `GESTOPPT: Sofortstopp gesetzt (earthx-harvest status).`, Exit 5 (F2) |
| Container | `compose.prod.yaml`: Harvest-Schritte und `harvester` binden `/var/lib/earthx/stopp` schreibgeschützt nach `/run/earthx-stopp` ein und setzen `EARTHX_SOURCE_STOP=/run/earthx-stopp/harvest` (Anker `x-harvest-env`). Ein Ordner, keine Datei, damit Setzen und Lösen im Container sichtbar werden |
| `gateway` | neuer Parameter `halt: Callable[[], bool] \| None` am `Gateway` (Gateway kennt keine Datei). Geprüft vor jedem Versuch (auch Wiederholungen, Weiterleitungen und `robots.txt`), nach jedem Warten auf Takt und Plätze und beim Lesen eines Körpers höchstens einmal je Sekunde. Gesetzt: `SourcesStopped`, ohne Bericht an den Schutz (kein Fehler des Hosts), ohne Wiederholung |
| Fehlerart | `SourcesStopped(BaseException)` in `gateway/errors.py`, **nicht** `GatewayError`: wie `asyncio.CancelledError` geht sie an `except Exception` und `except GatewayError` vorbei und beendet den Schritt, statt als Fehler eines Hosts gebucht zu werden (§1.1). Eine Zeile `gateway request` mit `gateway_error = stopped`, wo ein Versuch unterbrochen wurde |
| `source_gateway` | liest `EARTHX_SOURCE_STOP`; ohne Variable kein Schalter (Ottos lokaler Lauf, Tests). Variable gesetzt, Ordner fehlt: Fehler beim Öffnen (Mount vergessen), nie still offen. Prüft den Schalter schon beim Öffnen, vor der Verbindung zu Postgres |
| Schritte | ein gemeinsamer Rahmen in `discovery` für die `main` der Schritte: `SourcesStopped` (auch in einer `BaseExceptionGroup`) → eine Zeile `stopped: sources stopped on the server`, Exit-Code `EXIT_STOPPED = 76` (neben `EXIT_PAUSED = 75`). Die Ernte bucht den Lauf ihrer Quelle als unterbrochen, damit der nächste fortsetzt [A, beim Bau zu prüfen in `harvest.py`] |
| `harvester` | `_pulse` prüft den Schalter vor `schedule.tick()` und fängt `SourcesStopped`: eine Zeile `schedule pass skipped: sources stopped` je Puls, kein Neustart des Containers. Ersetzt `dc stop harvester` in §16 |
| Wächter | `warn "harvest: Sofortstopp gesetzt seit <Tag> (earthx-harvest resume)"`, solange die Datei da ist |
| nicht betroffen | `api`, `tiler`, `worker`, Kacheln aus dem eigenen Speicher, Ottos Doppelklick (`scripts/harvest-cycle.ps1`) (F1) |

### 2.2 Hostsperre im Repo (V8 b1)

- **Liste:** `backend/catalog/hosts.yaml` bekommt neben `address_separate` den Schlüssel `blocked`: je Host `reason` aus fester Liste (`provider_request`, `misbehaving`, `other`) und `blocked_on` (Tag); kein Freitext, kein Name, keine Adresse (öffentliches Repo). Geprüft von `catalog/hosts.py` wie `address_separate`: Hostname (`normalize_host`), keine IP, kein Muster, keine Doppelten (F3).
- **Wirkung:** `Policy.blocked_hosts` mit `default_factory` aus der Datei, deren Pfad `EARTHX_BLOCKED_HOSTS_FILE` nennt (gesetzt im `Dockerfile` auf die Datei im Image, so für alle Dienste aus `app`, `search`, `worker`; einmal je Prozess gelesen). `inspect_url` lehnt einen gesperrten Host und seine Subdomains ab, vor jeder Auflösung: `HostBlocked`, eine Unterart von `HostResting`, damit die Aufrufer ihn wie einen ruhenden Host führen (Linkprüfung `unchecked`, kein Ausblenden, kein Fehler des Eintrags). Ohne Variable (Tests, lokaler Runner) keine Liste. Ein gesperrter Host bleibt gesperrt, auch wenn ein Aufrufer ihn auf seine Allowlist setzt.
- **Abuse-Ziele kommen nicht hierher:** F10 aus M6-29 hält Ziele einer Meldung aus dem Repo; dafür ist die Netzsperre (§2.3). Die Liste ist für Hosts, deren Betreiber uns fernhalten will oder die sich schädlich verhalten (Folge aus M6-11 §9).
- **Volle Einträge:** Ein Host eines vollen Eintrags darf gesperrt werden (Kacheln und Aufträge scheitern dann mit `HostBlocked`); der Eintrag wird im selben oder nächsten PR ausgeschieden (`retired.yaml`). Ein Test meldet einen gesperrten Host mit eigener Zeile in `hosts` nicht als Fehler [A].

### 2.3 Netzsperre auf dem Server (V8 b2)

- **Datei:** `/etc/earthx/blocked-nets`, root, 0644, eine Zeile je Netz in CIDR, `#` für Kommentare; nicht im Repo. Nur IPv4 (Quellen werden nur über IPv4 abgerufen, `docs/betrieb.md` §11); Präfix /8 bis /32; keine Netze aus `BLOCKED_V4` (schon gesperrt); höchstens 256 Zeilen. Ungültige Zeilen bleiben unangewendet und werden gezählt (F4).
- **Kette:** `EARTHX-NETBLOCK` mit je Netz `-d <netz> -j EARTHX-NETBLOCK-REJECT` (`LOG` mit Grenze 6/min, Präfix `earthx-netblock: `, dann `REJECT icmp-admin-prohibited`). In `DOCKER-USER` als **erste** Regel, vor `ESTABLISHED,RELATED`, für `-i docker0` und `-i br-+`: auch eine laufende Verbindung in das Netz endet sofort.
- **Nachgeführt:** `earthx-docker-user` (ohne Argument, nach jedem Start von Docker) baut die Kette aus der Datei; `earthx-docker-user --nets` nur sie, neue Netze zuerst, veraltete danach (wie `set_allows`). Statusdatei `/run/earthx-netblock` (`nets=<angewendet>`, `invalid=<nicht angewendet>`), ohne Netz.
- **Befehl:** `deploy/firewall/netblock.sh` als `/usr/local/sbin/earthx-block` (`setup.sh`): `add <netz>` und `remove <netz>` ändern die Datei und rufen `earthx-docker-user --nets`; `list` zeigt Datei und Kette. Nur root. Ausgabe ins Terminal; ins Journal nur Anzahl, kein Netz.
- **Wächter:** `warn`, wenn `invalid` > 0 oder die Statusdatei fehlt, obwohl die Datei Netze hat; sonst `ok "netblock: <n> Netze gesperrt"`.
- **IPv6:** Die Kette gibt es für `ip6tables` nicht; eine IPv6-Zeile zählt als ungültig (F4). **„Nur IPv4“ gilt, solange die Docker-Netze in `compose.prod.yaml` ohne IPv6 sind** (Auflage zu F4 = 1): Ein Test in `backend/tests/compose/test_compose_prod.py` wird rot, sobald ein Netz eines Dienstes, der Quellen abruft, IPv6 bekommt (`enable_ipv6`, ein IPv6-Subnetz in `ipam`). Dann braucht die Netzsperre auch `ip6tables`.

### 2.4 Handbuch und Go-Live (V8 c)

- `docs/betrieb.md` §16 „Sofort“: Schritt 1 wird `sudo earthx-harvest stop` (statt Timer, Unit, `docker stop`, `dc stop harvester`); Schritt 3 wird `sudo earthx-block add <netz>` je Netz (statt `iptables -I` von Hand); „Wieder an“ wird `sudo earthx-harvest resume`, erster Lauf von Hand wie bisher; Netze bleiben gesperrt, bis Otto sie mit `remove` löst. Neuer kurzer Absatz „Host sperren“ (Liste in `hosts.yaml`, wirkt mit dem nächsten Release).
- `docs/betrieb.md` §14: Zeile `GESTOPPT: …` in der Tabelle; §13 Befund des Wächters.
- `docs/go-live.md`: Schritt in P6 (vor P6.6) „Sofortstopp und Netzsperre prüfen“ (§5); P6.1 nennt V8 schon als Vorbedingung.
- Nachtrag in `docs/plans/m6/m6-29-harvest-ohne-scan.md` §7a: V8 gebaut in M6-31.

### 2.5 Dateien und Umfang [A]

`backend/earthx/gateway/{client,policy,errors,__init__}.py`; `backend/earthx/discovery/{source_gateway,main}.py` und die `main` der Schritte; `backend/earthx/catalog/hosts.py`; `backend/catalog/hosts.yaml`; `backend/Dockerfile`; `compose.prod.yaml`; `deploy/harvest-cycle.sh`, neu `deploy/harvest-stop.sh`; `deploy/firewall/docker-user.sh`, neu `deploy/firewall/netblock.sh`; `deploy/systemd/earthx-harvest.service`; `deploy/setup.sh`; `deploy/monitoring/watch.sh`; `docs/betrieb.md`, `docs/go-live.md`, dieser Plan, Entscheidungslog; Tests. Geschätzt rund 350 Zeilen Code und Doku und 400 Zeilen Tests: über dem Richtwert von 400, weil Otto einen PR für V8 festgelegt hat.

## 3. Nicht in dieser Aufgabe

- Schutzschalter des Laufs, Fehlerarten, Ruhen je /24 (V1–V4): M6-30.
- Sperre für Abrufe von `api`, `tiler`, `worker` per Schalter (F1, Option 2).
- Egress-Proxy (KLAERUNGEN B8 Teil 2), zweite Adresse (R2), eigener Ausgang (R3, R4).
- Ottos lokaler Lauf: kein Schalter, keine Netzsperre (Windows, Docker Desktop).

## 4. Tests (beim Bau)

| Bereich | Fälle |
|---|---|
| `gateway` | Schalter vor dem ersten Versuch: kein Versuch, kein Bericht an den Koordinator; zwischen zwei Versuchen: keine Wiederholung; während des Wartens auf Takt; beim Lesen eines langen Körpers (Datei gelöscht bei `download`); `SourcesStopped` geht an `except Exception` vorbei; `halt` wirft selbst → als gesetzt behandelt |
| Hostsperre | gesperrter Host und Subdomain, nicht die Elterndomain; vor der Auflösung (Resolver nie gerufen); über Weiterleitung und `robots.txt`-Weiterleitung; über `check_url` für GDAL; `replace(policy, …)` behält die Liste; Allowlist hebt die Sperre nicht auf; Datei fehlt, unlesbar, falsche Form → Start scheitert mit Name der Variable, nicht des Werts; `hosts.yaml`: IP, Muster, Doppelte, unbekannter `reason`, Tag ungültig |
| `discovery` | `source_gateway` mit Variable ohne Ordner → Fehler; Schalter beim Öffnen → keine Verbindung zu Postgres; Rahmen der Schritte → Exit 76, auch aus einer `BaseExceptionGroup`; Linkprüfung bucht `HostBlocked` als `unchecked`; Puls des `harvester` überspringt und läuft weiter |
| `harvest-cycle.sh` | Schalter vor dem Start, zwischen zwei Schritten, Schritt endet mit 76: `GESTOPPT`, Exit 5, kein weiterer `compose run`, kein Commit, kein Push, Herzschlag nach F2; Unit kennt Exit 5 |
| Befehle | `earthx-harvest stop/resume/status` in einem Testordner; falsche Argumente, nicht root, Link statt Datei; `earthx-block add/remove/list`: gültig, Host-Bits gesetzt, /0–/7, privat, IPv6, doppelt, mehr als 256, Kommentar, CRLF |
| Firewall | im Namensraum (`unshare -rn`) wie die Tests von `EARTHX-AUTH`: Kette steht vor `ESTABLISHED`, für beide Bridges, zweiter Lauf gleich, `--nets` ergänzt zuerst und entfernt dann, leere oder fehlende Datei → leere Kette, Statusdatei ohne Netz, keine Ausgabe nennt ein Netz |
| Wächter | Schalter gesetzt → `warn`; Statusdatei der Netzsperre fehlt oder `invalid` > 0 → `warn`; sonst `ok` |
| Compose | `test_compose_prod`: Mount und Variable bei allen Harvest-Schritten und beim `harvester`, bei keinem anderen Dienst |

Laufen lasse ich die Tests der geänderten Module (`gateway`, `discovery`, `catalog/hosts`, `test_deploy_setup.py`, `test_deploy_harvest.py`, `test_harvest_cycle_script.py`, `test_deploy_watch.py`, `compose/test_compose_prod.py`), dazu `test_module_boundaries.py`, `ruff check backend`, `lint-imports` und `shellcheck` 0.9.0 über die geänderten Skripte, nacheinander. `.github/` bleibt unberührt.

## 5. Prüfung am Server (Go-Live-Schritt, neu in P6)

| # | Schritt | Erwartet |
|---|---|---|
| 1 | `sudo earthx-block add 192.0.2.0/24` (Dokumentationsnetz, RFC 5737); `sudo iptables -S DOCKER-USER \| head -n 3`; `sudo iptables -S EARTHX-NETBLOCK` | Sprung nach `EARTHX-NETBLOCK` als erste Regeln (beide Bridges), das Netz in der Kette |
| 2 | Aus einem Container (`dc run --rm --no-deps --entrypoint python harvest -c …` mit `socket.create_connection(('192.0.2.1', 443), 5)`) | sofort abgewiesen (unter 1 s), nicht erst nach 5 s; Zeile `earthx-netblock:` im Journal des Kernels |
| 3 | `sudo systemctl restart docker`, dann Schritt 1 | Kette wieder da |
| 4 | `sudo earthx-block remove 192.0.2.0/24`; Schritt 2 | Timeout nach 5 s (Netz nicht mehr abgewiesen) |
| 5 | `sudo earthx-harvest stop`; `sudo -u earthx earthx-watch --dry-run`; `sudo systemctl start earthx-harvest.service` | Wächter `WARNING   harvest: immediate stop set since …`; Lauf endet mit `GESTOPPT: Sofortstopp gesetzt, Lauf in Pruefen beendet …`, Unit nicht `failed` |
| 6 | `sudo earthx-harvest resume`; Wächter | keine Warnung mehr |

Vor P6.5 (Schlüssel der App): Ohne S8 überspringt systemd den Lauf; Schritt 5 dann mit `sudo -u earthx /srv/earthx/betrieb/deploy/harvest-cycle.sh` von Hand, der vor der Prüfung der App am Schalter endet. Kein Prüflauf für Otto lokal: Der Schalter wirkt nur mit dem Mount von `compose.prod.yaml`, die Kette nur unter Linux; die Logik decken die Tests.

## 6. Fragen an Otto

**F1 — Live-Abrufe für Nutzer beim Sofortstopp?** (föderierte Suche, Kartenbilder fremder Dienste, Kacheln aus Quell-COGs, Aufträge im `worker`)
1. Nein: Der Schalter hält nur Harvest-Lauf und `harvester` an. Nutzer-Abrufe gehen nur zu Hosts der Registry oder auf Anfrage eines Nutzers, das Muster einer Meldung kommt aus dem Harvest, und ein gemeldetes Netz sperrt die Netzsperre ohnehin für alle Container **(Empfehlung)**
2. Zweite Stufe `earthx-harvest stop --all`: dieselbe Prüfung in `api`, `tiler`, `worker` (Mount in drei weitere Dienste), Nutzer bekommen `503`; Kacheln aus dem eigenen Speicher laufen weiter
3. Immer alles anhalten

**F2 — Wie endet ein Lauf, wenn der Schalter steht?**
1. `GESTOPPT: …`, Exit 5, die Unit zählt 5 als Erfolg (kein `failed` neben der Warnung des Wächters); Herzschlag `fail` mit „GESTOPPT in <Schritt>“; kein Commit, kein PR; der Klon kehrt auf die Basis zurück und verwirft die halben Dateien des Laufs (der nächste Lauf macht sie neu; `protokoll.txt` und die Ausgaben bleiben) **(Empfehlung)**
2. Wie ein Abbruch durch ein Signal: Exit 143, Dateien bleiben im Klon, Otto räumt von Hand (§14)
3. Wie 1, aber die Teile des Laufs als Draft-PR `… (stopped)`

**F3 — Hostsperre im Repo: Ort und Form?**
1. Schlüssel `blocked` in `backend/catalog/hosts.yaml`, je Host `reason` (fester Code) und `blocked_on`; wirkt für alle Abrufe aller Dienste über die Vorgabe der `Policy` **(Empfehlung)**
2. Eigene Datei `backend/catalog/blocked_hosts.yaml`, sonst wie 1
3. In `backend/catalog/blocked.yaml` als `scope: host` mit `fetch: true` (mischt Ausblenden gelisteter Einträge und Sperre von Abrufen)

**F4 — Netzsperre: Datei, Umfang, Stelle?**
1. `/etc/earthx/blocked-nets`; nur IPv4, Präfix /8 bis /32, höchstens 256; Kette als erste Regel in `DOCKER-USER`, also auch laufende Verbindungen; Befehl `earthx-block` **(Empfehlung)**
2. Wie 1, Kette nach `ESTABLISHED,RELATED` (laufende Verbindungen bleiben bis zu ihrem Ende)
3. Wie 1, dazu IPv6 (nur der Proxy hat IPv6; er ruft keine Quellen ab)

## 6a. Antworten Otto (16.12.2026)

- **F1 = 1:** Der Sofortstopp hält nur Harvest-Lauf und `harvester` an; Abrufe für Nutzer laufen weiter.
- **F2 = 1:** `GESTOPPT`, Exit 5, die Unit zählt 5 als Erfolg; Herzschlag `fail`; kein Commit, kein PR; halbe Dateien des Laufs verworfen.
- **F3 = 1:** Schlüssel `blocked` in `backend/catalog/hosts.yaml`. Die Liste wirkt erst mit dem nächsten Release; so bleibt es. Für Eiliges ist die Netzsperre da, §16 sagt es so.
- **F4 = 1, mit Auflage:** nur IPv4, solange die Docker-Netze in `compose.prod.yaml` ohne IPv6 sind; ein Test hält das (§2.3).
- **`SourcesStopped` als `BaseException`:** angenommen. Ausdrücklich getestet werden die Wege über `asyncio.gather` und `asyncio.TaskGroup` und die Stellen mit `except Exception` in `discovery`: Der Stopp kommt durch, nichts wird als Fehler eines Hosts gebucht.
- **Umfang über 400 Zeilen:** angenommen, Begründung im PR-Text.

## 6b. Abweichungen beim Bau

- **Go-Live:** der Schritt aus §5 steht als **P6.5a** in `docs/go-live.md` (nach dem Schlüssel, vor dem ersten Lauf), dazu eine Zeile in §3 „Offene Prüfpunkte“.
- **Wächter:** Die Zeilen sind englisch wie alle Befunde des Wächters: `harvest: immediate stop set since <Tag> (earthx-harvest resume)`, `netblock: <n> network(s) blocked`, `netblock: <n> line(s) of the list not applied (earthx-block list)`, `netblock: no status of the chain; <n> network(s) listed (earthx-docker-user)`. `docs/betrieb.md` §13 führt sie.
- **Letzte Zeile des Laufs:** `GESTOPPT: Sofortstopp gesetzt, Lauf in <Schritt> beendet (earthx-harvest status).`; der Schritt steht drin, wie bei `FEHLER in <Schritt>`. `harvest-cycle.sh` prüft den Schalter auch nach jedem Schritt; `lines` läuft in einer Befehlsersetzung, dort prüfen die Aufrufer davor. `finish` prüft nicht mehr.
- **Ernte:** Keine neue Markierung, keine Migration. Ein Lauf, den der Stopp beendet, endet mit `finish_run` wie ein Abbruch: Status `interrupted`, wenn der Lauf schon einen Durchgang hatte, sonst `failed`, beides mit `stop_reason = upstream` aus der vorhandenen Liste; der nächste Lauf setzt fort.
- **`robots.txt`:** Leitet `robots.txt` eines Hosts auf einen gesperrten Host um, ruht der Host (`HostResting`), statt dass die Sperre des anderen Hosts gemeldet wird.
- **`earthx-block add` ohne Kette** (Docker läuft nicht): Die Zeile steht danach in der Datei, der Befehl endet mit Exit 1 und sagt, dass die Kette erst mit dem nächsten Start von Docker folgt.
- **IPv6-Test:** Das Netz `edge` hat IPv6, nur der `proxy` hängt daran; er ruft keine Quelle ab. Der Test lässt genau das zu und wird rot, sobald ein anderer Dienst an ein IPv6-Netz kommt, das Netz `default` IPv6 bekommt oder `setup.sh` IPv6 in den Vorgaben des Daemons setzt.
- **Nicht vom Schalter erfasst:** Werkzeuge, die Otto von Hand startet (`measure-tiles`, `bev-probe`, `meteoswiss-probe`), haben keinen Mount; sie laufen nur auf Ottos Aufruf. Die Netzsperre gilt auch für sie.

## 7. Log-Zeile

| Datum | Kurzfassung | Status | Dokumente |
|---|---|---|---|
| 2026-12-16 | M6-31 Plan: Sofortstopp als Datei auf dem Server (`earthx-harvest stop`, geprüft in `harvest-cycle.sh` und über `source_gateway` im `gateway`), Hostsperre `blocked` in `hosts.yaml`, Netzsperre als Kette `EARTHX-NETBLOCK` aus `/etc/earthx/blocked-nets`; Fragen F1–F4 | Vorschlag, Antworten offen | dieser Plan, `docs/betrieb.md` §16 |

## 8. Prüfungen in der Sitzung (Fassung 1)

Nur Doku geändert; nacheinander:

| Lauf | Ergebnis |
|---|---|
| `pytest backend/tests/test_plans_layout.py backend/tests/test_decision_log_format.py` | 9 passed |

## 8a. Prüfungen in der Sitzung (Fassung 3, gebaut)

Nacheinander, nie zwei Läufe gleichzeitig:

| Lauf | Ergebnis |
|---|---|
| `ruff check backend` | sauber |
| `PYTHONPATH=backend lint-imports --config .importlinter` | 19 Verträge gehalten, 0 gebrochen |
| `shellcheck` 0.9.0 (`-x`) über `setup.sh`, `firewall/docker-user.sh`, `firewall/netblock.sh`, `harvest-stop.sh`, `harvest-cycle.sh`, `monitoring/watch.sh` | sauber, kein SC2015 |
| `pytest backend/tests/earthx/gateway backend/tests/catalog backend/tests/test_module_boundaries.py` | 4645 passed |
| `pytest backend/tests/earthx/discovery` (darin `test_sources_stopped.py`: gather, TaskGroup, die Stellen mit `except Exception`) | 2010 passed; nach dem Nachtrag vom 17.12.2026 (unten) 2013 passed |
| `pytest` über `test_deploy_setup.py`, `test_deploy_stop_and_block.py`, `test_deploy_harvest.py`, `test_harvest_cycle_script.py`, `test_deploy_watch.py`, `test_deploy_auth.py`, `backend/tests/compose`, `test_plans_layout.py`, `test_decision_log_format.py` (mit `shellcheck` 0.9.0 im Pfad) | 953 passed, 2 skipped (`sshd` fehlt; läuft als root), beide nicht von dieser Aufgabe |

Die Tests der Firewall laufen in einem Netz-Namensraum (`unshare -rn`). Am Server prüft erst P6.5a (§5). `test_release_workflow.py` lief nicht: `ci.yml` und seine Platzhalter sind unberührt.

**Geprüft, ob die Tests greifen:** Mit `SourcesStopped` als Unterart von `Exception` werden 13 Tests in `test_sources_stopped.py` rot (Takt, Health, Kandidaten, Anzeige, Rasterprobe, Puls), als Unterart von `GatewayError` 21 (dazu Linkprüfung, Register, Ernte). Gemessen in einer Kopie außerhalb des Repos. *Nachtrag 17.12.2026 (Otto):* Auch `display_info.ask_all`, `display_raster.head_rasters` und das `main` von `raster_trial_probe` haben je einen Test: Ein normaler Fehler wird gebucht (`info_error`, `probe_error`, Exit 4), der Stopp kommt durch. Mit `SourcesStopped` als `Exception` werden alle drei rot.

**Nicht mit Postgres getestet:** `run_harvest`, `run_linkcheck`, `run_registers` und `schedule.tick`; die Datenbank-Aufrufe sind in diesen Tests ersetzt. Die Ernte bucht den Stopp nach §6b; das deckt ein Test über ersetzte Aufrufe.
