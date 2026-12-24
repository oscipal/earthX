# EarthX — Klärungen und Auslegungsregeln

Stand: 2026-09-18, überarbeitet nach den Entscheidungen vom 18.09.2026. Anlass der Ursprungsfassung: Die erste Kontrollrunde im neuen Chat-Projekt hat 17 Unklarheiten und Widersprüche in den Plandokumenten gefunden. Diese Datei löst sie auf.

**Rang:** `ENTSCHEIDUNGEN_2026-09-18.md` geht allen Dokumenten vor, auch dieser Datei. Danach gilt diese Datei vor `architekturplan.md`, `projektplan.md`, `projektuebersicht.md` und den Übergabedateien. Die sieben Hard Constraints in `ADDING_ESA_DATASETS.md` sind **aufgehoben**; die Datei gilt nur noch als Beschreibung des Code-Stands vom 13.08.2026.

**Status je Punkt:** *Festgelegt* = Korrektur eines Fehlers in den Dokumenten. *Vorschlag* = fachliche Auflösung durch Claude, gilt bis Otto widerspricht. *Aufgehoben* = gilt nicht mehr; die Überschrift bleibt als Historie stehen und nennt, was sie ersetzt.

---

## A. Entscheidungen, die bei Otto lagen — alle entschieden

| # | Frage | Ergebnis |
|---|---|---|
| A1 | Wortlaut von Hard Constraint 7 bestätigen | **Aufgehoben.** Die Hard Constraints sind als verbindliche Regeln gestrichen (ENTSCHEIDUNGEN §1); der Wortlaut wird nicht mehr gebraucht. |
| A2 | Repo öffentlich oder privat | **Entschieden: öffentlich**, und bleibt es vorerst (ENTSCHEIDUNGEN §4). Folgen siehe unten, Abschnitt D. |
| A3 | Neues Monorepo oder `biomass-viewer` weiterführen | **Entschieden: bestehendes Repo weiterführen, umbenannt in `earthX`**; kein neues Monorepo (ENTSCHEIDUNGEN §4). |
| A4 | Wer zeichnet BIOMASS-Fixtures auf, und was darf ins Repo | **Aufgehoben.** Es werden keine BIOMASS-Antworten aufgezeichnet. Fixtures sind synthetisch oder eindeutig offen lizenziert; BIOMASS kommt in CI, Cloud-Sitzungen und Fixtures nicht vor (ENTSCHEIDUNGEN §3, §4). |

Offen bleiben stattdessen: die Code-Lizenz für das öffentliche Repo, der erste token-freie Datensatz und eine token-freie Quelle für komplexe Quad-Pol-Daten. Sie stehen im Entscheidungslog.

---

## B. Auflösungen

### B1. Zustands-Audit: M0 oder M1? — *Festgelegt*

Der Audit selbst (Bericht, ADR-Entwurf, Stufe C) gehört zu **M0**. Die Entscheidung darüber und die Umsetzung der Konsequenzen gehören zu **M1**. Die M1-Tabelle im Projektplan meint "Konsequenzen aus dem Audit umsetzen".

### B2. "Identische Antworten" ohne Token prüfen — *Aufgehoben*

Ersetzt durch ENTSCHEIDUNGEN §1 und §3: Es wird kein Aufwand betrieben, das BIOMASS-Verhalten zu erhalten. Vertragstests gegen aufgezeichnete BIOMASS-Antworten und der Golden-Test mit Token entfallen.

Was bleibt, gilt jetzt allgemein für jeden token-freien Datensatz:

| Art | Was | Wo | Daten |
|---|---|---|---|
| Vertragstests | Form, Felder, Typen, Statuscodes der eigenen Endpunkte | CI und Cloud-Sitzung | aufgezeichnete Antworten **token-freier** Quellen, klein und bereinigt |
| Rechen-Tests | Dekomposition, Stitching, Tile-Rendering rechnen korrekt und unverändert | CI und Cloud-Sitzung | **synthetische** Mini-Fixtures (per Skript erzeugt) |

### B3. Dateinamen und Ablage — *Festgelegt*

Es gibt genau einen Satz Namen, im Repo unter `docs/` und identisch im Projektwissen des Chats: `UEBERGABE.md` bzw. `UEBERGABE_CHAT.md`, `projektplan.md`, `architekturplan.md`, `projektuebersicht.md`, `ADDING_ESA_DATASETS.md`, `KLAERUNGEN.md`, `ENTSCHEIDUNGSLOG.md`, `ENTSCHEIDUNGEN_2026-09-18.md`. Die Dateien mit Präfix `EarthX_` sind dieselben Dokumente unter ihrem Download-Namen und werden nicht mehr verwendet. `UEBERGABE_CHAT.md` gehört nur ins Projektwissen, nicht ins Repo.

**Nachtrag 2026-09-20:** `UEBERGABE_CHAT.md` ist als überholt gelöscht. Der Chat startet stattdessen mit `CLAUDE.md`, `ENTSCHEIDUNGEN_2026-09-18.md`, `ENTSCHEIDUNGSLOG.md`, dieser Datei und den Plandokumenten.

### B4. ENTSCHEIDUNGSLOG und ADRs — *Festgelegt*

ADRs unter `docs/adr/` sind die maßgebliche Begründung für Architekturentscheidungen. `docs/ENTSCHEIDUNGSLOG.md` ist das chronologische Verzeichnis **aller** Entscheidungen (auch Scope, Geschäft, Recht): eine Zeile pro Entscheidung mit Datum, Kurzfassung, betroffenen Dokumenten und Verweis auf das ADR, falls es eines gibt. Es ersetzt keine ADRs.

### B5. Übergabe-Widerspruch "kein Repo" — *Festgelegt*

Es gibt ein Repo, und die Umsetzung läuft dort über Claude Code. Der Chat ist der Planungsraum daneben. Der Satz "kein Repo als gemeinsame Ablage" in der Chat-Übergabe ist gestrichen.

### B6. `decomp.py` und `stac.py` verschieben? — *Aufgehoben*

Ersetzt durch ENTSCHEIDUNGEN §1: Bestehender Code darf umgebaut, verschoben und umbenannt werden. Die Module aus Architekturplan 3.1 sind die Zielstruktur; bestehende Dateien werden dorthin überführt, wenn es fachlich passt. Re-Exporte am alten Ort sind nicht nötig.

### B7. BIOMASS in pgstac — *Aufgehoben*

Ersetzt durch ENTSCHEIDUNGEN §1 und §3: BIOMASS kommt in der Plattform nicht vor und wird nicht nach pgstac aufgenommen — auch nicht als Collection-Metadaten. Der Prototyp-Code bleibt vorerst als Referenz im Repo und läuft unverändert lokal bei Otto weiter, außerhalb des Zielpfads.

### B8. Was ist das Gateway technisch? — *Vorschlag*

Das Gateway ist **zwei Dinge in zwei Ausbaustufen**, weil GDAL und `pystac_client` ihre HTTP-Zugriffe selbst ausführen:

1. **Bibliothek `gateway` (ab M1):** die einzige Stelle, die entscheidet, *ob* eine URL abgerufen werden darf (Host-Allowlist, Schema, Auflösung auf private Adressen, Limits pro Host), und die den HTTP-Client für eigene Requests stellt. Für Fremdbibliotheken gilt: Jede URL wird vor der Übergabe an rasterio/GDAL oder `pystac_client` durch `gateway` geprüft; `gateway` setzt außerdem zentral die GDAL-Konfiguration (Timeouts, erlaubte Dateiendungen, Proxy) und die Sitzungsparameter für `pystac_client`. Token-Logik ist nicht Teil des Gateways (ENTSCHEIDUNGEN §3).
2. **Egress-Proxy bzw. Netzwerk-Policy (ab M6, Cloud):** die eigentliche Durchsetzung. GDAL und alle anderen Clients laufen über einen Proxy mit derselben Allowlist; direkte Verbindungen nach außen sind auf Netzwerkebene gesperrt. Das deckt auch Redirects ab, die eine Bibliothek selbst verfolgt.

Der M1-Test "kein Request außerhalb des Gateways" besteht deshalb aus: (a) statischer Regel, dass HTTP-Bibliotheken nur in `gateway` importiert werden; (b) Tests, dass jede an rasterio oder `pystac_client` übergebene URL vorher `gateway` passiert hat. Die netzwerkseitige Prüfung kommt mit M6.

**Nachtrag 19.09.2026:** Im Zielpfad kommt `pystac_client` nicht mehr vor — `adr/0005` Regel IV schließt es aus (es folgt Redirects ungeprüft und verstößt damit gegen diese Auflösung) und setzt einen eigenen schmalen `httpx`-Client in `gateway`. Von den beiden Fremdbibliotheken oben bleibt damit GDAL/rasterio. Die Importregel nennt `pystac_client` weiterhin, damit es nicht durch die Hintertür zurückkommt.

**Nachtrag 2026-10-05 (`adr/0015`, F2):** Der eigene Objektspeicher ist ein Plattformdienst, kein Weg nach außen. Sein Client liegt im Modul `objectstore`; die einzige Ausnahme vom Client-Verbot ist der Import `earthx.objectstore.client -> botocore` (eine Zeile `ignore_imports` im Vertrag `http-only-in-gateway`). Der Endpunkt kommt ausschließlich aus der Konfiguration, nie aus Rezept, Anfrage oder Datenbank. Die Verbotsliste wird dabei um `botocore`, `urllib3` und weitere S3-Clients verschärft. Für Datenquellen gilt diese Auflösung unverändert.

**Nachtrag 2026-12-03 (`adr/0043`, I13 und I14, Freigabe Otto):** Zwei weitere Ausnahmen, beide eng begrenzt; sonst gilt B8 unverändert.

1. **Identity-Provider (Keycloak, I13 = 1):** Der Dienst `auth` ist kein Code der Plattform, sondern ein fremder Dienst wie der Proxy. Er darf nur zum SMTP-Relay des Versanddienstes (Port 587) und, ab Stufe L1 von `adr/0043` §4.5, nur zu den eingetragenen Login-Anbietern verbinden. Technisch gesichert durch ein eigenes Docker-Netz und eine Liste erlaubter Ziele in `deploy/firewall/docker-user.sh`; alles andere sperrt die Firewall und protokolliert es. Gebaut in M6-17 PR 0.

   **Nachtrag 2026-12-05 zu I13 (Plan `docs/plans/m6/m6-17a-idp-betrieb.md` §7a, F4 = 1, ausdrücklich freigegeben von Otto):** Damit Keycloak den Namen des Relays auflösen kann, darf aus seinem Netz zusätzlich UDP und TCP auf Port 53 zu den Resolvern des Servers gehen, sonst nichts. Die Resolver kommen aus der Konfiguration des Rechners (`/etc/resolv.conf`, hinter dem Stub von systemd-resolved dessen eigene), nie fest aus dem Repo; nur öffentliche IPv4-Adressen, und nur solange eine Adresse des Relays freigegeben ist. Gebaut in `deploy/firewall/docker-user.sh` (Kette `EARTHX-AUTH`) mit Tests in der Firewall-Prüfung (`backend/tests/test_deploy_setup.py`).
2. **`identity` zum Identity-Provider (I14 = 1):** Nur das Modul `earthx.identity.idp_client` darf einen HTTP-Client importieren, nur zur internen Adresse von Keycloak aus der Konfiguration, nie nach außen. Eigener Vertrag in `.importlinter` wie beim Objektspeicher, mit Test; gebaut in M6-17 PR 1.

**Nachtrag 2026-12-08 (I15, Freigabe Otto 08.12.2026; Plan `docs/plans/m6/m6-17b-konten-backend.md` §3.12, A8 = 1):** Eine dritte Ausnahme, eng begrenzt; sonst gilt B8 unverändert.

3. **`identity` zum SMTP-Relay (I15 = 1):** Nur das Modul `earthx.identity.mailer` darf `smtplib` importieren, nur zum Relay aus `EARTHX_SMTP_HOST` auf Port 587, mit STARTTLS und eigenem Zugang (Secret S25, `identity/smtp_password`), nie zu einem anderen Ziel. Es verschickt nur feste Vorlagen ohne freien Text: den Hinweis an die alte Adresse nach einer Änderung der E-Mail und die Vorwarnung vor dem Löschen eines ruhenden Kontos. Eigener Vertrag `smtp-only-in-identity-mailer` in `.importlinter`, Tests in `backend/tests/test_module_boundaries.py`, `backend/tests/earthx/test_no_outbound_outside_gateway.py` und `backend/tests/earthx/identity/test_mailer.py`; gebaut in M6-17b PR 1.

**Nachtrag 2026-12-18 (I16, Freigabe Otto 18.12.2026; Plan `docs/plans/m6/m6-23-sicherung-wal.md` §4.5, §13a, W9 = 1 mit Auflage b):** Eine vierte Ausnahme, eng begrenzt; sonst gilt B8 unverändert.

4. **Postgres zum Endpunkt der Sicherung (I16 = 1):** Der Dienst `postgres` ist wie Keycloak kein Code der Plattform; pgBackRest im Image schiebt das WAL-Archiv und die Sicherungen von dort nach `repo2` bei Scaleway. Er darf nur TCP 443 zu den Adressen von `s3.<region>.scw.cloud` (Region aus `EARTHX_BACKUP_REGION`, nur `fr-par`, `nl-ams`, `pl-waw`) und, solange davon eine erlaubt ist, UDP und TCP 53 zu den Resolvern des Servers, wie Keycloak (Nachtrag 2026-12-05); nur mit `EARTHX_WAL_ARCHIVE=on`, sonst nichts. Der Endpunkt kommt nur aus der Konfiguration. Technisch: eigenes Netz `backup-out` (Bridge `br-earthx-bk`) und Kette `EARTHX-BACKUP` in `deploy/firewall/docker-user.sh`, aufgelöst beim Start von Docker und alle 15 min; alles andere protokolliert und abgewiesen. **Auflage b, geschlossen:** Bis dahin hing `postgres` an `default` (nicht `internal`) und hatte darüber einen Weg nach außen, begrenzt nur durch `EARTHX-EGRESS` (keine privaten Netze). Jetzt ist `backup-out` sein einziges Netz mit `gw_priority`; Docker (ab 28, `setup.sh` prüft 28.1 und Compose 2.33) setzt den Standardweg nur über dieses Netz, `default` erreicht nur die Nachbarn im eigenen Netz. Damit hat `postgres` keinen anderen Weg nach außen, auch nicht bei ausgeschaltetem Archiv. Tests: `backend/tests/compose/test_compose_prod.py` (Netze von `postgres`, einziger Standardweg, Bridge, kein IPv6) und `backend/tests/test_deploy_setup.py` (Kette im Namensraum: nur 443 zum Endpunkt und DNS, nichts bei `off`). Gebaut in M6-23 PR 1.

**Nachtrag M5-44 (08.12.2026, `adr/0034` §12):** Der Satz „Token-Logik ist nicht Teil des Gateways“ gilt mit einer Ausnahme: `gateway` setzt den Nachweis des Nutzers nur für Key-Hosts aus der Registry (`backend/catalog/providers.yaml`, `credential` in `hosts.yaml`); es holt und speichert keinen. Der Asset-Proxy bleibt ohne Token-Injektion (`ENTSCHEIDUNGEN` §2). Gebaut in M5-46.

**Nachtrag M5-46 (19.12.2026, Plan `docs/plans/m5/m5-46-gateway-nachweis.md` §2, Otto G1 = 1):** Für Dateien auf Key-Hosts übergibt `readers` GDAL keine URL: GDAL liest über einen Opener von rasterio, dessen Bereichsanfragen über `gateway` gehen. Für diese Hosts verbindet GDAL sich also nicht selbst, und Punkt 1 oben („jede URL wird vor der Übergabe an rasterio/GDAL geprüft“) gilt dort strenger: Jede Anfrage selbst läuft durch `gateway`. Für alle anderen Hosts bleibt `/vsicurl/` wie bisher.

**Nachtrag Otto 23.12.2026 (M5-48, Plan `docs/plans/m5/m5-48-jobs-mit-key.md` §2.1, §9a, J2 = 1):** Eine eng begrenzte Ausnahme für einen internen Weg, keinen nach außen; sonst gilt B8 unverändert. **Socket `jobs → api` zum Öffnen des Keys:** Nur `earthx.jobs.key_socket` im `worker` verbindet sich mit einem Unix-Socket, und nur mit dem, den `earthx.api.key_socket` in `api` bindet; er liegt in einem eigenen Volume nur für `api` und `worker`, mit Rechten nur für deren Nutzer, ohne Port im Netz. Über ihn holt die Hülle `jobs` mit einem Einmal-Ticket (an Lauf, Versuch und Eigentümer gebunden, 30 s gültig, nur für einen abgeholten, laufenden Lauf) die geöffneten Werte des Keys des Eigentümers und meldet eine Ablehnung durch die Quelle; mehr nimmt der Socket nicht an. Es gibt keine weitere Kante (`jobs → identity` bleibt verboten) und keinen weiteren Socket. Der Worker-Kern (B9) bleibt zustandslos und berührt den Socket nicht. Ausgehende Lesezugriffe mit dem Key gehen weiter nur über `gateway` und nur an Key-Hosts der Registry (Nachträge M5-44, M5-46). Siehe `architekturplan.md` 3.1, Nachtrag Otto 23.12.2026.

### B9. "Reine Funktion" trotz I/O; lokaler Runner — *Festgelegt (Begriff präzisiert)*

Gemeint ist: Der Worker-Kern ist **plattformunabhängig und zustandslos**. Er hat keinen Zugriff auf Plattformdienste (Datenbank, Queue, Objektspeicher, interne APIs) und hält keinen Zustand zwischen Aufrufen. Lesender Zugriff auf die **Datenquellen** ist erlaubt und nötig, und zwar über die Bibliothek `gateway`, die deshalb auch im lokalen Runner mitläuft. Die Allowlist ergibt sich dort aus den aufgelösten Asset-Adressen des Rezepts. "Umgeht das Fetch-Gateway" im Architekturplan 7.7 meint nur: Die Zugriffe kommen von der IP des Nutzers statt von der Plattform.

**Nachtrag 02.10.2026:** Der Worker-Kern ist `processing`; `jobs` ist die Hülle mit Queue und Datenbank (Q4, 02.10.2026).

### B10. Capability-Flags und generische Operatoren — *Vorschlag (Auslegung)*

Capability-Flags werden **im Eintrag des jeweiligen Datensatzes** gesetzt: Jeder Datensatz schaltet jede Fähigkeit ausdrücklich frei. Generische Operatoren (Band-Math, Reprojektion) sind damit unbedenklich, weil sie nirgends stillschweigend gelten. Datensatzspezifische Operatoren (z. B. die polarimetrische Dekomposition) bleiben zusätzlich an eine Capability gebunden, die nur Datensätze mit passenden Daten setzen — für `decomp.py` ist das komplexe Quad-Pol-Daten (ENTSCHEIDUNGEN §3). Eine Registry-Prüfung (Test) verlangt für jeden Eintrag vollständig gesetzte Flags.

### B11. Lizenzregel — *Vorschlag (ersetzt den Satz in Projektübersicht §5)*

Drei Stufen, gesteuert über die Lizenz-Flags:

| Stufe | Voraussetzung | Was die Plattform tut |
|---|---|---|
| Katalogeintrag | keine (Metadaten + Verweis) | Beschreibung, Coverage Map aus Footprints, Link bzw. Weiterleitung zum Download bei der Quelle |
| Anzeige (Tiles, Quicklooks über eigene Dienste) | Weitergabe erlaubt **und** Bearbeitung erlaubt | dynamische Tiles, Stretch, Reprojektion |
| Processing | wie Anzeige; bei `commercial_use = false` nur im Gratis-Tier | Operatoren, Jobs, Datacube |

ND-Datensätze (keine Bearbeitung) sind damit **nur als Katalogeintrag mit Link** zulässig, solange keine Rechtsberatung etwas anderes ergibt, weil schon reprojizierte Tiles eine Bearbeitung sein können. NC bleibt zulässig.

**Nachtrag 2026-11-27 (Otto, B11 = 1; Entscheidung vom 25.11.2026, Log-Zeile „Lizenzstufe für volle Einträge“ vom 2026-11-25):** Für volle Einträge gilt die Stufe `processing` nur für Lizenzen der Klassen K1 und K2 (Weitergabe und Bearbeitung erlaubt, höchstens Namensnennung). K3 (gleiche Bedingungen), K4 (nicht kommerziell) und K5 (keine Bearbeitung) bleiben `catalog`; gelistete Einträge bleiben `catalog`. Die Tabelle oben nennt die Voraussetzungen von `processing` und `bei commercial_use = false` nur für das Gratis-Tier; sie bleibt als Rahmen, die Entscheidung vom 25.11. ist enger und geht ihr vor. Umsetzung: `licence_class` in `backend/catalog/licenses/terms.yaml`, `adr/0033` §6.2.

**Nachtrag 2026-11-29 (`adr/0039` F7–F9 = 1, Otto 28.11.2026; Wortlaut bestätigt Otto, 29.11.2026, im PR zu A1, #469):** Die Stufe hängt künftig an der Klasse *und* am Weg. Gelistete Einträge auf dem Weg „Anzeige“ bekommen die Stufe `display`: K1 und K2 wie bisher; K3 Anzeige ja, kein Export; K4 Anzeige ja, solange es kein kostenpflichtiges Angebot gibt (Schalter `paid_offer` in `backend/catalog/display_rules.yaml`); K6 und K7 nie. Für K5 gilt die engere Stufe `display_unmodified`: nur das unveränderte Kartenbild der Quelle, keine Kopie, kein eigener Stil. Ein unverändert durchgereichtes Kartenbild ist keine Bearbeitung [A, kein Rechtsrat]; Umprojektion und eigener Stil wären es. Der Satz oben zu ND-Datensätzen gilt damit für alles außer diesem Kartenbild. Der volle Weg bleibt beim Nachtrag vom 27.11.2026 (`processing` nur K1/K2). Umsetzung: `backend/earthx/catalog/display.py`, `docs/plans/anzeige/a1-stufe-anzeige.md` §2.

### B12. Pflichten pro Datensatz — *Festgelegt*

Maßgeblich ist die Onboarding-Checkliste in `projektuebersicht.md` §5, ergänzt um Punkt 10: "Zuletzt erfolgreich geprüft" ist gesetzt und sichtbar. Die Coverage Map ist dort Pflichtpunkt (ENTSCHEIDUNGEN §5). Die Kurzliste in der Übergabe ist nur eine Zusammenfassung.

### B13. Registry: Dataclass oder YAML? — *Vorschlag*

Gestuft, mit gleichbleibender Schnittstelle:

1. **M1 bis M4:** `DatasetConfig` als Python-Dataclass in `datasets.py`. Diese Datei liegt im Modul **`catalog`**, nicht unter `earthx/datasets/` (Otto am 19.09.2026, M1-04): `architekturplan.md` 3.1 hält `datasets/<id>` von allem Generischen isoliert, `catalog` könnte die Einträge dort nicht lesen. `earthx/datasets/<id>/` bleibt datensatzspezifischem **Code** vorbehalten, nicht den Metadaten.
2. **Ab M5 (Harvester, Git-Review):** Kuratierte Definitionen liegen als YAML unter `catalog/`; `datasets.py` wird zum Lader, der daraus dieselben `DatasetConfig`-Objekte erzeugt. Aufrufer merken nichts.
3. pgstac wird aus derselben Quelle befüllt; es gibt nie zwei gepflegte Wahrheiten.

**Nachtrag 2026-11-07 (M5-13, `adr/0025` §7, F8):** Stufe 2 ist umgesetzt. Die Einträge liegen als je eine YAML-Datei unter `backend/catalog/datasets/`, ausgeschiedene in `backend/catalog/retired.yaml` (`backend/` statt Repo-Wurzel, weil der Build-Kontext `./backend` ist). `catalog.datasets.registry()` liest sie einmal je Prozess streng in dieselben `DatasetConfig`-Objekte; Prototyp-Einträge liegen in `backend/catalog/prototype/` und nie im Image (`adr/0024` R4, R5).

**Nachtrag 2026-11-15 (`adr/0033` §4, §14, M5-40):** Punkt 3 heißt für gelistete Einträge: Jede Entscheidung (Quelle, Lizenzkatalog, Freigabe je Herausgeber, Lauf-Freigabe, Sperre) liegt nur in Git; der Inhalt gelisteter Einträge liegt nur in Postgres, weil Titel, Beschreibung, Ausdehnung und Links Metadaten der Quelle sind, keine Kuratierung. Postgres hält von den Entscheidungen nur eine abgeleitete Kopie, die `catalog-load` aus dem Image schreibt. Volle Einträge bleiben YAML im Image wie oben; gelistete lädt kein Prozess in die Registry.

**Nachtrag 2026-11-16 (M5-36, G1 = 1):** Zur Registry gehört `backend/catalog/hosts.yaml` mit den Grenzen je Host (eine Zeile je Host, für alle Instanzen zusammen). Jeder Host eines vollen Eintrags hat genau eine Zeile, jede Zeile einen solchen Host; die Prototyp-Instanz hält die Hosts ihrer Einträge in einer eigenen `hosts.yaml` neben ihnen.

**Nachtrag 2026-11-29 (`adr/0039` §3, §10.2 A1; Otto, 29.11.2026, F6 = 1 im PR zu A1, #469):** Der Anzeige-Block gelisteter Einträge liegt nur in Postgres (`earthx_listed_display`, Migration 042), keine Datei je Eintrag; die Regeln des Anzeige-Wegs (`backend/catalog/display_rules.yaml`) liegen in Git. Die Anzeige-Stufe je Block ist eine abgeleitete Kopie, die `catalog-load` aus `terms.yaml` und `display_rules.yaml` schreibt.

**Nachtrag 2026-12-08 (QS-1b, `plans/querschnitt/takt-je-adresse.md`):** `hosts.yaml` hat neben `hosts` die Liste `address_separate` (Hostnamen wie die Allowlist, mit Subdomains; keine IP, kein Muster, keine Doppelten, kein Host mit eigener Zeile). Hosts darin und Hosts mit eigener Zeile teilen ihre Adresse nicht mit anderen Hosts; alle übrigen gelisteten Hosts takten je Adresse. Die Liste ist leer.

**Nachtrag 2026-12-17 (A21a, `plans/anzeige/a21-statistik-auf-der-karte.md` §4.2, F2 = 1, Otto 16.12.2026):** Die
Grenzsätze der Statistik-Karte sind eine Entscheidung in Git: `backend/catalog/boundaries.yaml` nennt je Quelle Land,
Lizenz (K1/K2 aus `terms.yaml`), Quellenvermerk und Ebenen, je Stand Adresse und SHA-256 der Datei. Die Dateien liegen
nie im Repo; der Worker holt sie über `gateway`, prüft den Hash und legt Kacheln und Schlüssel im Objektspeicher unter
`reference/boundaries/` ab, ohne Frist. Postgres hält davon die abgeleitete Kopie `earthx_boundary_set` (geschrieben von
`catalog-load`) und die Schlüssel `earthx_boundary_key` (geschrieben vom Bau), keine Geometrie (Migration 055).

### B14. Skills — *Vorerst nicht im Repo* (Stand 19.09.2026)

Die drei Skills (`atomic-commits`, `code-cleanup`, `readme-updater`) liegen weiterhin nur in Ottos persönlicher Claude-Code-Umgebung. Sie werden **vorerst nicht** ins Repo kopiert.

Folge: `CLAUDE.md` verweist nicht mehr auf sie, sondern sagt die Regel selbst — kleine, thematisch getrennte Commits mit aussagekräftiger Nachricht; vor dem PR die geänderten Dateien aufräumen. Eine Cloud-Sitzung darf sich auf keinen Skill verlassen, der nicht im Repo liegt. Kommen die Skills später doch dazu, ersetzt der Verweis die Regel wieder; bis dahin gilt der Text in `CLAUDE.md`.

---

## C. Folgen für M0 — *Aufgehoben*

Ersetzt durch `ENTSCHEIDUNGEN_2026-09-18.md` §6 ("M0 neu"). Dort steht die verbindliche Reihenfolge der M0-Schritte.

---

## D. Folgen der Öffentlichkeit des Repos

Aus ENTSCHEIDUNGEN §4, hier zum Nachschlagen:

- Keine Secrets, Tokens, echten `.env`-Werte oder internen URLs im Repo, in Issues, PRs oder Logs. Vor dem ersten autonomen Lauf die Git-History einmal auf versehentlich eingecheckte Secrets prüfen.
- Fixtures nur synthetisch oder aus Daten mit eindeutig offener Lizenz. BIOMASS-Daten kommen darin nicht vor.
- Bug-Report-Issues enthalten ausschließlich bereinigte technische Angaben; die vollständige Meldung bleibt außerhalb von GitHub (Projektplan 6.1). Sicherheitsmeldungen nie als öffentliches Issue.
- Cloud-Sitzungen nicht öffentlich teilen, ohne sie auf sensible Inhalte zu prüfen.
- Ohne geklärte Code-Lizenz ist öffentlich sichtbarer Code rechtlich nicht zur Nutzung freigegeben; die Lizenzentscheidung steht bei Otto aus.
