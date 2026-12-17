# M6 — Server und Konten: Plan

**Stand:** 30.11.2026, **Fassung 2** (Antworten Otto vom 30.11.2026 eingearbeitet, §12a), Stand von `main` nach #474. Fassung 1 (Entwurf) im Draft-PR [#475](https://github.com/oscipal/earthX/pull/475).
**Aufgabe:** Planung von M6 (Auftrag Otto, 30.11.2026). **Stufe C:** nur Dokumente, kein Produktivcode, ein Draft-PR.
**Zuschnitt (Otto, 30.11.2026, Log-Zeile „Zuschnitt von M6“):** Teil 1 ist der Server-Teil und läuft parallel zur A-Reihe aus `adr/0039` (A3–A11). Teil 2 folgt nach dem Server-Teil und nach der A-Reihe: Login, Konten, Schlüssel der Nutzer (`adr/0034`, M5-44 bis M5-48), Datenschutzprüfung und die API für Bänder mit gemessenem Look (`adr/0041`).
**Grundlage:** `projektplan.md` §1.1, §1.2, §4 (M6 und Block nach M5); `architekturplan.md` 3.1, 3.2, 6.5, 9–12; `ENTSCHEIDUNGEN_2026-09-18.md` §3, §4; `KLAERUNGEN.md` B8, B9, B13; `adr/0002`, `adr/0012` (K7), `adr/0015` §9.3, `adr/0022` §7.6, §8, `adr/0025` §6.5, §6.6, `adr/0033` §14, `adr/0034`, `adr/0039`, `adr/0041`; `plans/m5/m5-24-takt-und-health.md`, `plans/m5/m5-25-json-ld-sitemap.md`, `plans/m5/m5-27-abnahme.md` §15, `plans/m5/m5-35-skalierbarkeit.md` §7, §10, `plans/m5/m5-41-pgvector.md`, `plans/m5/m5-23-vektorsuche.md`, `plans/m5/m5-40-gelistete-in-postgres.md`, `plans/m5/m5-67-harvest-automatisch.md`, `plans/anzeige/a2-pruefschritt.md`; Backlog „Offene Punkte nach M5“; Entscheidungslog ab 28.11.2026.
**Rangfolge:** `ENTSCHEIDUNGEN_2026-09-18.md` > `KLAERUNGEN.md` > dieser Plan > `CLAUDE.md`.
**Geändert in diesem PR:** dieser Plan, die Ordnerzeile in `docs/plans/README.md` und eine Zeile im Entscheidungslog. Unverändert bleiben `backend/`, `frontend/`, `scripts/`, `compose/`, `docker-compose.yml`, `.github/`, `.claude/`, `CODEOWNERS`, `CLAUDE.md`, Backlog und ADRs.

**Belegstufen** wie in `adr/0034`: **M** in dieser Sitzung gemessen; **P** am Primärdokument gelesen (im Repo mit Pfad); **P\*** Primärseite über das Abrufwerkzeug eines Hilfsagenten gelesen, sinngemäß, vor einer Annahme an der Quelle prüfen; **S** Suchtreffer oder Vorwissen, Wortlaut nicht geprüft; **A** eigene Ableitung. Preise stehen mit dem Datum der Quelle; in dieser Sitzung ist nichts gekauft, kein Konto angelegt und keine Datenquelle abgefragt (`adr/0002`).

---

## 0. Kurzfassung

1. **Teil 1 = ein Server, auf dem die Plattform so läuft wie bei Otto lokal**, nur mit Domain, TLS, Takt und Harvest automatisch, Backups, Überwachung und Deployment aus `main`. Dreizehn Aufgaben M6-01 bis M6-13 (§5), zusammen rund 16–19 PRs.
2. **Teil 1 fasst kaum Code an, den A3–A11 ändern.** Die Plattform bekommt eine Überlagerung (`compose.prod.yaml`), einen Proxy, Skripte unter `deploy/` und einen neuen Workflow. Kachelroute, `gateway`, `discovery` und Frontend-Quelltext bleiben unberührt; jede Berührung steht in §7. Zwei Gleichlauf-Tests fangen ab, was die A-Reihe neu hinzufügt (Pfade des Proxys, Schritte des Harvest-Laufs).
3. **Der Harvest muss auf den Server, nicht nur der Takt** [A]: Der Inhalt gelisteter Einträge liegt nur in Postgres (B13, Nachtrag 15.11.). Ein Lauf auf Ottos PC füllt Ottos Datenbank, nie die des Servers. Damit braucht der Server einen Weg in den Git-Review; `adr/0025` §6.5 hat P2/P3 ausdrücklich für M6 offen gelassen (F12).
4. **Anbieter (F1 = 2, Otto 30.11.2026):** ein dedizierter Hetzner-Server der AX-Klasse in Falkenstein oder Nürnberg, Hetzner Object Storage als verwalteter S3 (`adr/0012` K7, F17 = 1), Sicherung bei einem zweiten Anbieter mit Object Lock; rund **55–67 € je Monat** netto plus Aufpreis für die Platten und einmalige Einrichtungsgebühr (§10). Die Preise sind Suchtreffer (Stufe S); **Preis vor der Bestellung auf hetzner.com prüfen** (§11). Die Messung aus `adr/0022` Stufe 2 kommt vor der Bestellung (M6-01, F2 = 1).
5. **Größe (F3 abweichend, Otto 30.11.2026):** 8 Kerne, 64 GB ECC, mindestens 1 TB NVMe im RAID 1. Nachteile des dedizierten Servers in §4.2. Der Objektspeicher wächst mit A4/A6 bis unter 1 TB (`adr/0039` §9). Rechnung in §3.
6. **Form (F4):** `docker compose` auf der VM wie lokal, mit Überlagerung für Produktion, Images aus GHCR per Digest; kein Kubernetes für einen Server.
7. **Öffentlich erst mit Rechtstexten (F6):** Bis Impressum, Datenschutzerklärung, Quellcode-Link (AGPL §13) und Grenzen je IP stehen, läuft der Server hinter einer Zugangssperre; Processing bleibt bis zu den Kontingenten aus Teil 2 gesperrt oder nur für Otto.
8. **Teil 2:** zuerst Datenschutzprüfung und ADR „Identität und Konten“, dann Login, dann M5-44 bis M5-48 nach `adr/0034`, dazu Logs ohne Kennungen und die API für Bänder mit gemessenem Look. Sieben eigene Aufgaben M6-14 bis M6-20 plus die fünf Schlüssel-Aufgaben (§6).
9. **Nicht zugeordnet** sind Teile des alten M6-Inhalts (Processing Units, Quota-Ledger, CDN, OpenTelemetry, Lasttest, Python-Client, Egress-Proxy) und die Vermerke aus M5-35: F16.
10. **Siebzehn Fragen F1–F17 (§12)**, von Otto am 30.11.2026 beantwortet (§12a): F1 = 2, F3 abweichend, alle übrigen = 1; der neue Workflow unter `.github/workflows/` (F5) erst mit dem Auftrag der jeweiligen M6-Aufgabe.

---

## 1. Auftrag und Grenzen

**Teil 1 (Otto, 30.11.2026)**, parallel zu A3–A11:

- ein Server mit der Plattform;
- Takt und Harvest automatisch, einschließlich der Proben aus `adr/0039` (Prüfschritt `harvest-display`), die heute stundenlang auf Ottos PC laufen;
- Proxy für `/datasets/`, `/sitemap.xml`, `/sitemaps/`, `/robots.txt` (M5-25);
- `EARTHX_PUBLIC_URL`, TLS und Domain;
- Backups von Postgres und Objektspeicher;
- Überwachung;
- Deployment aus `main`.

**Teil 2**, nach Teil 1 und nach der A-Reihe: Login, Konten, Schlüssel nach `adr/0034`, Datenschutzprüfung (das `gateway` loggt Pfade mit Kennungen), API für Bänder mit gemessenem Look.

**Grenzen dieses Plans:** keine Secrets, keine Adressen von Servern, keine Domain (die wählt Otto), keine exakten AOIs. Kosten und Konten nur mit Ottos Freigabe (Projektplan §1.1: „Deployment, Secrets, kostenpflichtige Dienste“ nie ohne Otto). Änderungen an `.github/` brauchen Ottos ausdrückliche Erlaubnis je Aufgabe (`CLAUDE.md`); M6-07 fragt sie an (F5).

---

## 2. Ausgangslage [P]

| Stelle | Stand | Folge für M6 |
|---|---|---|
| `docker-compose.yml` | Topologie für lokal und CI: `postgres` (PostGIS, pgvector, eigenes Image), `objectstore` (Garage v2.4.1, ein Knoten), `api`, `tiler`, `worker`, `harvester`, Einmal-Dienste (`pgstac-migrate`, `catalog-load`, `objectstore-secrets`, `objectstore-init`) und Dienste im Profil `harvest`/`measure`; Ports 5432, 3900, 8000–8003 veröffentlicht; `shared_buffers=512MB`, `work_mem=16MB` | Produktion braucht eine Überlagerung: keine offenen Ports außer dem Proxy, Neustartregeln, Grenzen, Log-Rotation, eigene Postgres-Werte |
| `backend/Dockerfile` | ein Image, Stufen `app`, `search` (Modell der Vektorsuche), `runner`; wird lokal gebaut, nirgends veröffentlicht | Images in eine Registry (GHCR) |
| Frontend | nur Entwicklungsserver (`npm run dev`); `vite.config.ts` leitet 13 Pfade an `api` bzw. `tiler` weiter; `BASE` ist leer, alle Aufrufe sind relativ | statischer Build hinter einem Proxy mit denselben Pfaden genügt, ohne Änderung am Quelltext |
| `EARTHX_PUBLIC_URL` | in `api`, Vorgabe `http://localhost:5173`; ohne Wert antworten Sitemap und `robots.txt` mit `404` (M5-25 §4.1) | im Deployment die öffentliche Adresse |
| `EARTHX_TILER_URL`, `S3_PUBLIC_ENDPOINT` | Vorgaben `localhost:8001` bzw. `:3900`; signierte Ergebnis-Links gelten nur für `S3_PUBLIC_ENDPOINT` (`adr/0015` §6.3) | beide auf öffentliche Adressen; der S3-Endpunkt muss vom Browser erreichbar sein |
| Objektspeicher in Produktion | `adr/0012` K7: „Produktion bleibt verwalteter S3“; `adr/0015` §9.3: ohne Codeänderung, Voraussetzungen SigV4, Pfad-Stil, Lebenszyklus mit Präfix, Rechte je Schlüssel getrennt | Anbieter mit S3, der das kann (F1) |
| Takt | `EARTHX_HARVESTER_SCHEDULE` (`on`/`off`, Vorgabe `off`) im `harvester`; stündlicher Puls, Health-Check täglich, `materialize` nach `cadence`; Sperre über Postgres-Advisory-Lock auf eigener Verbindung (M5-24) | auf dem Server `on`; ohne Pooler kein Problem mit der Sperre (§4.3) |
| Harvest-Lauf | `scripts/harvest-cycle.ps1` (557 Zeilen, Windows PowerShell 5.1) auf Ottos PC: Takt, Ernte je Quelle, Lizenzen, Bericht, Linkprüfung (4–10 h für den Bestand, 180 min je Lauf), Anzeige-Prüfung (`budget_minutes` 60), Kandidaten, Register, Freigabe nach Regeln, Commits, Push, PR, Warten auf vier Pflicht-Checks, Merge mit Ottos `gh`-Zugang (M5-67, `adr/0025` §6.5 Nachtrag 24.11.) | unter Linux neu; Git-Weg ohne Ottos Rechner (F12) |
| Git-Review | `adr/0025` §6.5: P1 (Ottos Zugang) für M5; „P2 oder P3 als Frage mit M6“; Nachtrag 24.11.: kein Secret der Plattform, kein self-hosted Runner | F12 |
| Gelistete Einträge | Inhalt nur in Postgres; `adr/0033` §14 nennt für M6 „Sicherung der Datenbank“ und „Bestand in der Cloud neu ernten statt Ottos lokale Datenbank zu übertragen“ | Backup ist Pflicht; Erstbefüllung F14 |
| Messung Rechenort | `adr/0022` F2 = 1: Stufe 2 (Test-VMs R1 AWS Frankfurt, R2 Oregon) **vor der Wahl in M6**, nur nach Ottos Freigabe, grob unter 10 €; Shortlist §7.6 nennt Anbieter mit verwaltetem Kubernetes im Raum Frankfurt | Shortlist passt nicht mehr zur Form „ein Server“ (F1, F2) |
| Ausgehende Anfragen | nur über `gateway` (B8); `User-Agent` der Instanz (`EARTHX_USER_AGENT`, ohne `@`); Grenzen je Host in `hosts.yaml` und Plätze je Host in Postgres (M5-36, M5-37); Egress-Proxy als zweite Stufe von B8 „ab M6“ | IP und Infoseite F11; Egress-Proxy F16 |
| Logs | JSON-Logs; `gateway._log` schreibt `gateway_path` (Pfad mit Kennungen, ohne Query), `RequestIdMiddleware` Pfad und Status; uvicorn ohne eigenes Access-Log (M3-16) | Proxy-Log ohne volle IP (M6-04); Kennungen im Pfad: Teil 2 (M6-15, M6-16) |
| Prototyp-Quellen | laden nur mit `EARTHX_PROFILE=local` (`adr/0024` R5) | Server mit `EARTHX_PROFILE=cloud` |
| Vor öffentlichem Betrieb | AGPL §13 (Quellcode-Link, `ENTSCHEIDUNGEN` §4), Nominatim/ODbL, Copernicus-Attribution, Nutzungsbedingungen (`m5-27-abnahme.md` §15.4); Ratenbegrenzung je IP mit dem ersten öffentlichen Deployment (Log 20.09.2026); Rechtsrat vor Betrieb mit Keys (`adr/0034` F9) | M6-12; F6 |
| `identity` | Modul ist leer (`__init__.py`) | Teil 2 |

---

## 3. Bedarf: Größe des Servers

Gerechnet für **10⁶ gelistete Einträge** (M5-35 F3 = 1) und die heutigen vollen Einträge. Messwerte aus den genannten Plänen [M dort], Summen [A].

| Teil | Grundlage | Bedarf bei 10⁶ |
|---|---|---|
| Gelistete Einträge in Postgres | M5-40 §3: 10⁶ Zeilen mit Collection-JSON rund 1,6 GB | 1,6 GB |
| Suchtabelle (`tsvector`, Trigramme) | M5-66: 356 MB heute; Heap wächst mit dem Bestand | 2–4 GB [A] |
| Embedding `halfvec(384)` mit HNSW | M5-41: Tabelle 0,9–1,6 GB, Index 1,1 GB; Durchsatz bricht ein, wenn der Index nicht in `shared_buffers` passt (pgvector #700, dort zitiert) | 2–3 GB, davon 1,1 GB heiß |
| Harvest-Tabellen | Log 19.11.: rund 1 GB (576/363/46 MB) bei ~2·10⁵ Funden | 3–5 GB [A] |
| pgstac (materialisierte Items), Caches, Queue | heute klein | < 2 GB [A] |
| **Postgres gesamt** | | **10–15 GB Daten; `shared_buffers` 4–8 GB, damit HNSW und heiße Heaps im Speicher liegen** |
| `api` | Modell der Vektorsuche rund 0,7 GB je Instanz (M5-23) | ~1,5 GB |
| `tiler` | GDAL-Cache, Fäden; CPU-lastig | 2–4 GB, 2–4 Kerne unter Last |
| `worker` | Job-Grenzen: Speicher 1,5 GB, Bytes 5 GB je Job (M5-30); Pyramidenbau als Faden | 2 Slots: ~4 GB RAM, ~10 GB Arbeitsplatte |
| Einbetten | 64 Texte/s auf 4 vCPU (M5-23); 10⁶ einmal ≈ 4,3 h, danach nur neue | Kerne während der Läufe |
| Harvest, Linkprüfung, Anzeige-Prüfung | I/O-lastig, Abstand je Host; Linkprüfung 4–10 h für den Bestand; Anzeige-Prüfung 60 min je Lauf | wenig CPU, viel Wartezeit |
| Objektspeicher | Übersichten: GLO-30 < 1 GB, swissALTI3D 0,4–0,9 GB je Fassung; Ergebnisse 7 Tage; **A4/A6: Vektor 100–300 GB, Raster 320–520 GB, zusammen unter 1 TB** (`adr/0039` §9) | heute < 20 GB, mit der A-Reihe bis ~1 TB |
| Ausgang | Kacheln: 100 000 je Tag × 50 KB ≈ 150 GB/Monat (`adr/0039` §9) | ≤ 1 TB/Monat am Anfang [A] |

**Ergebnis [A]:** RAM 32 GB reichen knapp (Postgres 8 + Prozesse 10 + Seiten-Cache für Postgres und GDAL), 64 GB lassen Luft für Einbetten und Jobs neben Harvest. CPU: 8 dedizierte Kerne; die Kacheln sind der einzige Teil, der auf Nutzer wartet, und geteilte vCPUs schwanken. Platte: NVMe ≥ 0,5 TB lokal (Postgres, WAL, Arbeitsverzeichnisse, Images); der Objektspeicher liegt beim verwalteten S3 (K7) und wächst dort nach Verbrauch.

**Entschieden (Otto, 30.11.2026, F3):** 8 Kerne, 64 GB ECC, ≥ 1 TB NVMe im RAID 1. Damit passt die Rechnung mit Luft: `shared_buffers` 8–16 GB, HNSW und heiße Heaps ganz im Speicher, Einbetten neben Harvest und Jobs.

---

## 4. Stand der Technik, Optionen, Empfehlung

**Wie belastbar die Zahlen sind:** Drei Hilfsagenten haben am 30.11.2026 recherchiert. Die Seiten der Anbieter (`hetzner.com`, `docs.hetzner.com`, `backblaze.com`, `scaleway.com`, `ovhcloud.com`, `letsencrypt.org`, `caddyserver.com`, `garagehq.deuxfleurs.fr`, `docs.github.com`, `pgbackrest.org`, `rfc-editor.org`) waren aus der Sitzung nicht abrufbar (DNS gesperrt). **Alle Preise sind deshalb S** (Suchtreffer mit Textauszug), meist ohne Datum der Seite; „Stand“ nennt das Datum des Treffers oder der Drittquelle. Lesbar waren GitHub-Seiten (P\*). Vor einer Bestellung prüft Otto jeden Preis auf der Seite des Anbieters (§11).

### 4.1 Anbieter und Region (F1)

**Rahmen:** Rechenort EU im Raum Frankfurt (`adr/0022` F1); EU reicht für Konten und AOIs, Schweiz nur auf Kundenwunsch (`adr/0022` F7, Rechtsfrage offen); Firmensitz in der EU wegen CLOUD Act (Rechtsfrage, nicht beantwortet); AVV nach Art. 28 DSGVO; verwalteter S3 in Produktion (`adr/0012` K7).

| Anbieter | Standort | 8 vCPU / 32 GB | 16 vCPU / 64 GB | Traffic | IPv4 | S3 je TB | Sitz, AVV | Beleg |
|---|---|---|---|---|---|---|---|---|
| Hetzner Cloud (CCX, dedizierte vCPU) | Nürnberg, Falkenstein (kein Frankfurt) | CCX33 **138,49 €** | CCX43 **275,99 €** | 20–40 TB inkl., darüber ~1 €/TB | 0,50 € | Object Storage 6,49 € inkl. 1 TB und 1 TB Ausgang, darüber ~5 €/TB | DE; AVV als Klick-Vertrag | S, Auswertung der Hetzner-API vom 05.11.2026 (Drittseite); Preise 2026 zweimal erhöht (01.04., 15.06.) |
| Hetzner Dedicated (AX) | Falkenstein | AX42-1 187,30 € (vorher 97,30 €) | AX102-1 452,30 € | n. g. | n. g. | wie oben | DE; AVV | S, **widersprüchlich** (andere Quellen nennen kleinere Aufschläge) |
| netcup Root Server | Nürnberg, Wien | RS 4000 G12 (12 Kerne, 32 GB) 27,08 € | RS 8000 G12.5 ~75 € netto [A] | „unmetered“ | n. g. | n. g. | DE; AVV n. g. | S, Stand 10/2025, vermutlich überholt (Forenbericht: +70–110 % ab 09/2026) |
| OVHcloud VPS | u. a. Frankfurt [S] | VPS-4 (8/24 GB) 23,37 $ | VPS-5 40,40 $ | „unlimited“ | n. g. | ~9,5 $ | FR; AVV | S, schwach; geteilte Kerne |
| Scaleway POP2 | Paris u. a. | 211,70 € | 430,70 € | n. g. | 2,92 € | ~10 € | FR; AVV | S |
| IONOS Cloud (dediz. Kerne) | Frankfurt | ~339 € | n. g. | n. g. | n. g. | ~7 € | DE; AVV (schwach belegt) | S, Drittquelle |
| STACKIT | DE, AT | 294,60 € | n. g. | n. g. | n. g. | 30 € | DE; AVV | S, Preisliste 2024 |
| T Cloud Public (OTC) | Magdeburg, Biere | ~231 € | n. g. | gestaffelt | n. g. | n. g. | DE; AVV-Dokument | S, Drittquelle |
| Exoscale | Frankfurt | ~232,75 € | n. g. | 1 TiB, dann ~20 $/TB | n. g. | ~25 $ | **CH**; AVV | S, undatiert |
| UpCloud | Frankfurt | 130–192 € | 270–384 € | „Fair Transfer“ | n. g. | 20 € | FI; AVV n. g. | S, drei Seiten, drei Werte |
| AWS `eu-central-1` (m7i) | Frankfurt | ~353 $ [A aus 0,483 $/h] | ~705 $ [A] | 100 GB frei, dann 0,09 $/GB | ~3,65 $ | 24,5 $ | US-Konzern | S |

„n. g.“ = nicht gefunden.

**Nachtrag Otto (30.11.2026), Preis der AX-Klasse:** Laut Suchtreffern kostet ein AX42 mit 64 GB rund **46–57 € je Monat netto**, CCX33 seit der Preisrunde vom 15.06.2026 rund 138 € [S; trackvps.com/hetzner-cloud-pricing, bex.co vom 17.09.2026, sideship.moritarot.com; gelesen 30.11.2026]. Die Zeile oben (AX42-1 187,30 €) stammt aus einem anderen Suchtreffer und widerspricht dem; die Recherche hatte die Dedicated-Preise schon als widersprüchlich vermerkt. **Preis vor der Bestellung auf hetzner.com prüfen.** Ob das Grundmodell schon ≥ 1 TB NVMe je Platte hat oder ein Aufpreis für größere Platten anfällt, ist offen (§11, O1).

**Nachtrag M6-02 (30.11.2026, `adr/0042` §4.2, §11):** Die Preise dieses Abschnitts sind überholt. Gewählt ist der **AX42-1** in FSN1 für 97,30 € plus 1,70 € IPv4, also 99,00 € je Monat netto, einmalig 49 € Einrichtung [P, Otto, Konfigurator 30.11.2026]. Der Treffer „AX42-1 187,30 €“ war nach dem Vergleich mit dem Konfigurator der Preis des AX42-2 (mit ECC) [A]; die Spanne 46–57 € trifft nicht zu.

**Verwaltetes Postgres** gibt es mit pgvector und PostGIS bei OVH, STACKIT, Exoscale, UpCloud, IONOS und AWS [S], bei Hetzner nicht [S]. Ob pgstac (eigene Rollen, Schema, Migration) dort läuft und welche pgvector-Fassung (`halfvec` braucht ≥ 0.7, `adr/0026` §14 verlangt ≥ 0.8.4) angeboten wird, ist bei keinem Anbieter geklärt (§11). **Empfehlung [A], mit F1 = 2 ohnehin so:** Postgres selbst im Compose wie heute (eigenes Image aus M5-43), weil pgstac, pgvector-Fassung und Messwerte daran hängen; verwaltetes Postgres erst mit einem zweiten Server.

**Abuse-Regeln:** Hetzner verbietet laut Suchtreffer „the scanning of foreign networks or foreign IP addresses“ und darf ohne Vorankündigung sperren [S]. Ein Harvest über HTTP mit eigenem `User-Agent`, `robots.txt` und Abstand je Host ist kein Portscan [A]; ob Hetzner das bei Tausenden Hosts genauso sieht, ist nicht belegt (§11). Für IP-Bereiche von Hetzner oder OVH als schlechter angesehen als AWS fand sich kein Beleg; Hetzner-Adressen gelten bei IP-Diensten als Rechenzentrum [S].

**Optionen:**

1. **Hetzner Cloud CCX in Nürnberg oder Falkenstein, Hetzner Object Storage als S3, Backups bei einem zweiten Anbieter (Empfehlung der Fassung 1)** [A]: deutscher Anbieter mit AVV; dedizierte vCPU; stündlich abgerechnet, also dieselbe Maschine für die Messung M6-01 und eine spätere Vergrößerung ohne Umzug; S3 und Server beim selben Anbieter (Ausgang zwischen beiden laut Anbieter ohne Aufschlag, nicht geprüft); rund 200 km von Frankfurt, Latenz zu AWS `eu-central-1` laut Vorwissen wenige Millisekunden [S], M6-01 misst sie.
2. **Hetzner Dedicated** (mehr RAM und Platte je Euro, aber Einrichtungsgebühr, kein Snapshot, RAID selbst; Preis widersprüchlich). **Gewählt (Otto, 30.11.2026, F1 = 2)**, mit Hetzner Object Storage (F17 = 1).
3. **netcup Root Server** (auf dem Papier am günstigsten; Preise nach der Erhöhung 09/2026 unklar; kein S3 gefunden).
4. **Anbieter in Frankfurt** (IONOS, UpCloud, Exoscale, AWS): Quellen am nächsten, aber 1,5- bis 2,5-fach teurer [S]; Exoscale mit Sitz in der Schweiz, AWS US-Konzern.

### 4.2 Größe (F3)

**Entschieden (Otto, 30.11.2026, abweichend von der Empfehlung):** dedizierter Hetzner-Server der AX-Klasse, 8 Kerne, 64 GB ECC, mindestens 1 TB NVMe im RAID 1, Falkenstein oder Nürnberg. Grund (Otto): Seit der Preisrunde vom 15.06.2026 kostet CCX33 (8 vCPU, 32 GB) rund 138 € netto, ein AX42 mit 64 GB laut Suchtreffern rund 46–57 € [S, §4.1].

Die Empfehlung der Fassung 1 war CCX33 mit 32 GB und Wechsel nach Messwerten; nach §3 trägt der AX-Server Teil 1 mit mehr Luft bei RAM und Platte.

**Nachteile des dedizierten Servers** und wie der Plan sie auffängt:

| Nachteil | Folge | Ausgleich im Plan |
|---|---|---|
| **Kein Snapshot** | Vor einem Update oder Umbau gibt es kein Zurück auf Knopfdruck | Images per Digest (Rückweg beim Deploy, M6-07); nächtliche Sicherung und monatlicher Restore-Test (M6-08); Einrichtung als Skript (M6-05) |
| **Kein Umbau auf eine andere Größe** | Mehr RAM oder Kerne heißt neuer Server und Umzug | Größe mit Luft gewählt (§3); Umzug = Wiederherstellung nach Handbuch, geübt im Restore-Test |
| **Einrichtungsgebühr** | einmalige Kosten je Server, auch beim Umzug | in §10 als offener Einmalposten; vor der Bestellung prüfen |
| **Ausfall heißt Wiederherstellen** | Defekte Hardware tauscht Hetzner, aber Betriebssystem und Daten stellt Otto selbst wieder her; bei Totalverlust neuer Server | RAID 1 gegen Plattenausfall; `deploy/setup.sh` und `docs/betrieb.md` (M6-05) für den Neuaufbau; Sicherung bei einem zweiten Anbieter (M6-08); RTO im Restore-Test gemessen; Objektspeicher liegt getrennt beim verwalteten S3 und überlebt den Server |

Dazu [A]: Software-RAID (mdadm) und Überwachung der Platten (SMART, Zustand des RAID) gehören in M6-05 und M6-09; Firewall auf dem Rechner (nftables), weil die Cloud-Firewall entfällt.

**Nachtrag M6-02 (30.11.2026, Otto 14:55; `adr/0042` §4.2, §5):** F3 ist neu entschieden: **AX42-1** in FSN1, AMD Ryzen 7 PRO 8700GE (8 Kerne/16 Threads), **64 GB DDR5 ohne ECC**, 2 × 512 GB NVMe im RAID 1 (mdadm), 1 Gbit/s, Traffic unbegrenzt. Das ersetzt „64 GB ECC, ≥ 1 TB NVMe“ hier, in §0 und in §3. Grund: ECC kostet bei Hetzner in jeder Klasse rund 90 € je Monat mehr (AX42-2 187,30 €, EX63-4 237,30 € gegen EX63-1 147,30 €) [P, Otto, Konfigurator 30.11.2026]; nach §3 reichen 64 GB und ~0,5 TB lokal, weil die Objekte im Object Storage liegen. Ausgleich: Postgres mit Daten-Prüfsummen, nächtliche Sicherung mit Object Lock (M6-08), monatlicher Restore-Test; Wiedervorlage ECC in M6-14/M6-15, vor dem ersten Konto. Der Standort hat einen gemessenen Nachteil: +0,8 s bei kalten Kacheln aus Oregon, für EU-Quellen abgeleitet rund +0,1 s (M6-01).

### 4.3 Form des Deployments (F4)

| Option | Aufwand für eine Person | Rückweg | Ausfall beim Deploy | Einmal-Jobs, Zeitpläne | zweiter Server |
|---|---|---|---|---|---|
| **Compose auf der VM mit Überlagerung, Images per Digest** | gering, wie lokal [A] | vorigen Digest setzen, `up -d` [A] | Sekunden für `api`/`tiler`; mit `docker-rollout` (P\*, github.com/Wowu/docker-rollout) nahezu keiner | `docker compose run --rm` aus systemd-Timern (`Persistent=true` holt Verpasstes nach) [A] | zweites Compose-Projekt für Worker [A] |
| Kamal 2 (MIT) | mittel, eigenes Modell | eingebaut | keiner (kamal-proxy) [P\*] | keine Zeitpläne | dafür gebaut |
| k3s / Kubernetes | hoch | ja | keiner | CronJob | einfach |
| Nomad | hoch; BSL-Lizenz [S] | ja | keiner | periodic | ja |
| Docker Swarm | mittel; Zukunft unklar [S] | ja | keiner | kein Cron | ja |
| Coolify, Dokploy | mittel; Weboberfläche mit Docker-Zugriff als Angriffsfläche [A] | Oberfläche | eingeschränkt [S] | eingebaut | ja |

Watchtower (Pull-Update) ist seit 17.12.2025 archiviert, die Betreuer raten von Forks ab [P\*, github.com/containrrr/watchtower]. Ein self-hosted Runner auf dem Server liefe Workflow-Code eines öffentlichen Repos auf dem Produktivrechner [A] und ist nach `adr/0025` §6.5 (Nachtrag 24.11.) ohnehin ausgeschlossen.

**Empfehlung:** Compose mit Überlagerung, Images aus GHCR per Digest, Zeitpläne über systemd-Timer; der Takt bleibt im `harvester` (M5-24). Ein Pooler für Postgres ist auf einem Server nicht nötig, damit bleibt die Sitzungssperre des Takts gültig (Vermerk M5-27 §15.4). Kamal erst, wenn Ausfallfreiheit ohne eigene Skripte verlangt wird.

**Deployment aus `main`** [S, docs.github.com]: Push per SSH aus einem Workflow, ausgelöst nur durch `push` auf `main`, Bau und Tests mit `needs` davor; Secret nur in der Umgebung `production` (Forks bekommen keine Secrets); `pull_request_target` meiden; `permissions` je Job minimal, Actions per SHA gepinnt [A]. Herkunftsnachweis mit `actions/attest` (`attest-build-provenance` ist ab v4 nur noch ein Wrapper) [P\*]. OIDC ersetzt Cloud-Schlüssel, nicht den SSH-Zugang zu einer eigenen VM [A]; wirksamer ist ein eigener Benutzer mit `command=`-Beschränkung in `authorized_keys` [A]. Wer in der Gruppe `docker` ist, ist faktisch root [A].

### 4.4 Backups (F9)

| Weg | RPO / RTO bei 10–50 GB [A] | Für | Gegen | Beleg |
|---|---|---|---|---|
| **`pg_dump -Fc` nächtlich + `pg_dumpall --globals-only`, verschlüsselt mit age, als Objekt mit Datum** | ≤ 24 h / Stunden (Indizes inkl. HNSW neu) | einfach, versionsfest, passt zu Object Lock | Extensions müssen auf dem Ziel in gleicher Fassung da sein; `search_path` per `ALTER DATABASE` fehlt im Dump; Fehler bei parallelem Restore partitionierter Tabellen (pgstac partitioniert) | S, postgresql.org |
| pgBackRest (Basis + WAL, PITR) | Minuten / Dutzende Minuten | clientseitig verschlüsselt, zwei Ziele | Projekt im April 2026 kurz archiviert, seit Mai von Sponsoren fortgeführt; v2.60.1 vom 16.11.2026 [P\*, github.com/pgbackrest/pgbackrest]; Werkzeug im Postgres-Image | P\*/S |
| WAL-G | Minuten | ein Binary, libsodium | ohne libsodium-Build früher still Klartext (CVE-2021-38599) | S |
| Barman Cloud | Minuten | reif | nur serverseitige Verschlüsselung | S |

**Was nicht nachholbar ist [A]:** Entscheidungen liegen in Git; gelistete Einträge, Harvest-Zustand, Health- und Linkprüfungen sind nachholbar, aber nur mit Stunden bis Tagen Anfragen an die Quellen (`adr/0033` §14). Nicht nachholbar sind erst in Teil 2 Konten und Keys. **Objektspeicher:** Ergebnisse (7 Tage), Übersichten (30 Tage) und Anzeige-Dateien aus A4/A6 (30 Tage) laufen ab und sind neu berechenbar; beim verwalteten S3 trägt der Anbieter die Haltbarkeit, ein Verlust des Servers berührt sie nicht (Argument für K7). Garage auf einem Knoten mit Replikationsfaktor 1 nennt die Garage-Doku besonders anfällig bei Fehlern der Metadaten [S].

**Ziele** (netto, Stand der Treffer): Backblaze B2 6,95 $/TB, Object Lock auch im Modus Compliance [S, Oktober 2026]; Scaleway Object Storage mit Object Lock, Glacier ~2–2,5 €/TB [S]; Hetzner Storage Box BX11 3,20 €/TB ohne Object Lock [S]; Wasabi 7,99 $/TB seit 01.07.2026 mit 90 Tagen Mindestdauer und 1 TB Mindestmenge [S]; AWS Glacier Deep Archive und OVH Cold Archive mit 180 Tagen Mindestdauer [S]. Für einige zehn GB rotierende Dumps zählen Object Lock, Region und Mindestdauer, nicht der Preis [A].

**Empfehlung:** Teil 1 nächtlicher verschlüsselter Dump zu einem **anderen** Anbieter mit Object Lock (Compliance, 30 Tage), Kandidat Backblaze B2 in der EU-Region (offen, §11) oder Scaleway; kein Backup der Nutzdaten im S3; monatlicher Restore-Test mit Zeitmessung. Teil 2 (Konten, Keys): pgBackRest mit WAL-Archiv dazu.

### 4.5 Secrets außerhalb des öffentlichen Repos (F8)

| Weg | Für | Gegen | Beleg |
|---|---|---|---|
| **Dateien auf dem Server außerhalb des Checkouts (z. B. `/etc/earthx/secrets/`, 0600), eingebunden über Compose `secrets:` bzw. `*_FILE`** | wie heute bei `S3_ACCESS_KEY_FILE`; nicht in `docker inspect` sichtbar | Dienst muss Dateien lesen | S, docs.docker.com |
| `.env` mit Werten auf dem Server | einfach | Werte als Umgebungsvariable sichtbar (`docker inspect`) [A] | A |
| sops + age im Repo | versioniert | Chiffrat öffentlich und dauerhaft; widerspricht `CLAUDE.md` („keine Secrets … in Commits“) | S/P |
| systemd-creds | an den Rechner gebunden | nach Verlust des Servers ohne Notfallkopie weg | S |
| Vault/OpenBao, Infisical, Doppler, 1Password | Rotation, Audit | Kosten, Dienst mehr, Startabhängigkeit; bei ~10 Secrets und einer Person überdimensioniert [A] | S |
| GitHub-Umgebung `production` | nur für den Deploy-Schlüssel | nicht rücklesbar (kein Backup) | S |

**Empfehlung:** Dateien + Compose `secrets:`; nicht geheime Einstellungen in `.env`; ein verschlüsseltes Notfallpaket (alle Secrets, Wiederherstellungsanleitung, Schlüssel der Sicherung) im Passwortmanager und eine Offline-Kopie bei Otto; der Schlüssel der Sicherung liegt getrennt von den Zugangsdaten des Sicherungsziels; Rotation jährlich und bei Verdacht. Bei verwaltetem S3 erzeugt Otto die Dienstschlüssel je Prozess beim Anbieter statt `objectstore-secrets`.

### 4.6 Ausgehende IP (F11)

- **Belegt [S]:** `robots.txt` nach RFC 9309 (bei 5xx gilt „complete disallow“); `429` mit `Retry-After` (RFC 6585, RFC 9110); ein beschreibender `User-Agent` mit URL zu einer Seite mit Kontakt (IETF-Entwurf, kein RFC); Nominatim höchstens 1 Anfrage/s für die ganze Anwendung, ein Faden auf einer Maschine; CDSE zählt je Konto, nicht je IP (STAC 5 Anfragen/s, 4 parallele Downloads); AWS S3 antwortet bei Überlast `503 Slow Down`; geo.admin.ch Fair Use 20 Anfragen/min im Schnitt auf REST-Diensten, mehr nach Absprache; Earth Search veröffentlicht keine Grenzen (eigene Messung 19.09.2026: kein `429`, Log).
- **Nicht belegt:** dass Reverse-DNS auf eine Infoseite üblich ist; ein ausdrückliches Verbot von IP-Rotation durch einen der Anbieter; namentliche Sperren ganzer Hoster-Bereiche (nur Anekdoten) [S].
- **IPv6:** GitHub ist nur über IPv4 erreichbar; ausgehend nur IPv6 braucht NAT64 [S]. Dual-Stack, ausgehend IPv4 bevorzugt [A].
- **Getrennte IP für Harvest und Kacheln** trennt den Ruf, kann aber wie das Verteilen von Grenzen wirken, wenn eine Quelle je IP zählt [A].

**Empfehlung:** eine feste IPv4 (plus IPv6) für alles, Reverse-DNS mit passendem Vorwärtseintrag, Infoseite und `User-Agent` mit Link darauf; Grenzen je Ziel-Host wie heute (`hosts.yaml`, Plätze in Postgres), nie je IP; keine Rotation, keine zweite IP für Grenzen. Vor dem ersten Harvest vom Server fragt Otto beim Hoster nach, ob ein höflicher Harvest über Tausende Hosts zulässig ist.

### 4.7 Proxy, TLS, Domain

| | Caddy 2 | Traefik v3 | nginx + certbot |
|---|---|---|---|
| Aufwand hier | eine Datei, HTTPS automatisch [S] | Labels und dynamische Konfiguration, hier kaum gebraucht [A] | zwei Teile, Erneuerung selbst [A] |
| Stand | v2.11.9 vom 05.11.2026 [P\*] | v3.8.0 vom 23.11.2026 [P\*] | — |

Let’s Encrypt verkürzt die Laufzeit (Standard 64 Tage ab 10.02.2027, 45 Tage ab 16.02.2028) [S, letsencrypt.org 02.12.2025]; Erneuern von Hand scheidet damit aus. OCSP ist seit 06.08.2025 abgeschaltet [S]. Grenzen: 50 Zertifikate je Domain und Woche, 5 je gleicher Namensmenge [S]; das Datenverzeichnis des Proxys liegt auf einem Volume [A].

**CDN** (Projektplan M6 „CDN vor dem Tiler“): Cloudflare cacht am Rand und verbirgt den Ursprung, leitet aber die IPs der Besucher über einen US-Anbieter (DPF vom EuG am 03.09.2025 bestätigt, Berufung C-703/25 P anhängig) [S]; EU-CDNs nicht recherchiert. **Empfehlung:** Caddy, ohne CDN in Teil 1, Cache-Kopfzeilen der Kacheln so, dass ein EU-CDN später passt (F16).

### 4.8 Überwachung und Logs (F10)

| Option | Umfang | Kosten / Stand |
|---|---|---|
| healthchecks.io | Herzschläge für Zeitpläne | Hobbyist 0 $, 20 Checks [S, Seite undatiert]; Standort nicht geprüft |
| Better Stack Uptime | HTTP-Check und Herzschläge | 0 $, 10 Monitore, „für persönliche Projekte“ [S] |
| UptimeRobot | HTTP-Check | kommerzielle Nutzung im Gratis-Tarif widersprüchlich [S] |
| Beszel | Rechner- und Container-Kennzahlen, Alarme | MIT, v0.21.2 vom 12.11.2026 [P\*] |
| Uptime Kuma | Checks, Push | 2.5.12 vom 17.11.2026 [P\*]; braucht einen zweiten Rechner, um den Server von außen zu sehen [A] |
| Prometheus, Grafana, Alertmanager, Exporter | voll | sechs Teile zu pflegen [A] |

Promtail ist seit 02.03.2026 am Ende, Nachfolger Grafana Alloy [S]. Docker rotiert `json-file` ab Werk nicht [S]. OpenTelemetry für FastAPI ist weiter 0.x-Beta [S]; ein Export per OTLP wäre ein ausgehender Request, dessen Verhältnis zu B8 zu klären ist [A]. IP-Adressen sind personenbezogen; eine Frist von 7 Tagen für Zugriffslogs mit IP ist verbreitete Praxis, aber nicht als Vorgabe einer Aufsichtsbehörde belegt [S] (§11).

**Empfehlung:** ein externer Dienst für HTTP-Check, Zertifikat und Herzschläge (Takt, Harvest-Lauf, Sicherung), dazu Beszel auf dem Server; Alarm per E-Mail und Push an Otto; Logs mit Rotation (Größe, Anzahl), Proxy-Log mit gekürzter IP und 7 Tagen Frist. Prometheus und OpenTelemetry erst mit Lasttest (F16).

---

## 5. Teil 1 — Aufgaben (Server, parallel zu A3–A11)

Spalten: **Stufe** nach Projektplan §1.2; **PRs** geschätzt [A]; **FE** = Frontend beteiligt; **Überschn.** = berührt Code, den A3–A11 ändern (Einzelheiten §7).

| Nr. | Aufgabe | Stufe | PRs | hängt ab von | FE | Überschn. |
|---|---|---|---|---|---|---|
| **M6-01** | Rechenort messen (`adr/0022` Stufe 2) | C | 1 | F1, F2, Freigabe Kosten | nein | nein |
| **M6-02** | ADR-Entwurf „Betrieb auf einem Server“ | C | 1 | Antworten F1–F17, M6-01 | nein | nein |
| **M6-03** | Produktions-Compose und Image des Frontends | B | 2 | M6-02 | Build, kein Quelltext | `docker-compose.yml` nur gelesen |
| **M6-04** | Proxy, TLS, Domain, öffentliche Adressen | B | 1 | M6-03, F7 | nein (liest `vite.config.ts` im Test) | neue Pfade der A-Reihe |
| **M6-05** | Server einrichten und härten, Betriebshandbuch | B | 1 | M6-02, F1, F3 | nein | nein |
| **M6-06** | Secrets und Konfiguration | B | 1 | M6-05, F8 | nein | nein |
| **M6-07** | Deployment aus `main` | B | 2 | M6-03–M6-06, F5 | nein | `.github/` (neuer Workflow) |
| **M6-08** | Backups und Wiederherstellung | B | 1–2 | M6-05, M6-06, F9 | nein | Migrationen der A-Reihe (nur Restore-Test) |
| **M6-09** | Überwachung und Alarme | B | 1–2 | M6-05, F10 | nein | nein |
| **M6-10** | Takt und Harvest auf dem Server | B | 2 | M6-07, M6-06, F12, F13, F14 | nein | Schritte in `harvest-cycle.ps1` |
| **M6-11** | Ausgehende IP und Höflichkeit | B | 1 | M6-05, F11 | nein | nein |
| **M6-12** | Öffentlicher Betrieb: Rechtstexte und Grenzen je IP | C, dann B | 1–2 | M6-04, F6, Rechtsrat | **ja** (Links im App-Rahmen) | App-Rahmen im Frontend |
| **M6-13a** | Go-Live-Anleitung (`docs/go-live.md`) | C | 1 | M6-03–M6-12 | nein | nein |
| **M6-13b** | Abnahme Teil 1 mit Belegen am Server | C | 1 | M6-13a, Go-Live am Server | nein | nein |

**Summe Teil 1:** 13 Aufgaben, 16–19 PRs, davon 2 Stufe C mit Ottos Messung bzw. Entscheidung. **Nachtrag 03.12.2026:** M6-13 ist in M6-13a und M6-13b geteilt (14 Aufgaben, 17–20 PRs).

### M6-01 — Rechenort messen

- **Ziel:** die Bedingung aus `adr/0022` F2 erfüllen („Stufe 2 vor der Wahl in M6“) und die Zahlen für F1 liefern.
- **Umfang:** Otto startet nach Freigabe je eine kleine VM (4 vCPU, 16 GB, wenige Stunden) und führt die Befehle aus `adr/0022` §8.3 aus; Auswertung nach den Schwellen S1–S3 (§8.4) als Bericht und Nachtrag in `adr/0022`. Regionen nach F2 = 1: R1 (AWS Frankfurt), R2 (Oregon) und **R-H auf einer kleinen Hetzner-Cloud-VM im selben Rechenzentrum wie der geplante AX-Server**, vor dessen Bestellung. Ausgabe nur Kürzel und Zahlen.
- **Stufe C**, 1 PR (Bericht). Keine Session legt Konten oder VMs an. Die Befehle stehen im Plan der Aufgabe als `local-check`-Block (`docs/lokale-pruefung.md`), nicht im Chat.
- **Abhängigkeiten:** F1 (Kandidat), F2 (Regionen), Ottos Freigabe der Kosten.
- **Frontend:** nein. **Überschneidung:** keine.

### M6-02 — ADR „Betrieb auf einem Server“

- **Ziel:** Ottos Antworten auf F1–F17 als Architekturentscheidung festhalten (`CLAUDE.md`: Architekturentscheidungen als ADR). Nummer: die nächste freie (heute `0042`).
- **Umfang:** Anbieter, Region, Größe, Form, Backups, Secrets, Überwachung, ausgehende IP, Git-Weg des Harvest; Nachträge in `architekturplan.md` 12.1, 12.2, 15.3, `projektuebersicht.md` §16, `adr/0012` (Anbieter des S3), `adr/0022` §7.6, `adr/0025` §6.5.
- **Stufe C**, 1 PR; Modell `architect`.
- **Abhängigkeiten:** Antworten; Messung M6-01, falls F1 eine Region betrifft, die sie prüft.
- **Frontend:** nein. **Überschneidung:** keine.

### M6-03 — Produktions-Compose und Image des Frontends

- **Ziel:** dieselbe Topologie wie lokal, für einen Server tauglich, ohne die Basisdatei umzubauen.
- **Umfang, PR 1:** `compose.prod.yaml` als Überlagerung (`docker compose -f docker-compose.yml -f compose.prod.yaml`): Images per Digest statt `build`, keine veröffentlichten Ports außer dem Proxy, `restart: unless-stopped`, Grenzen für Speicher und CPU je Dienst, Log-Treiber mit Rotation, `EARTHX_PROFILE=cloud`, `EARTHX_HARVESTER_SCHEDULE=on`, `EARTHX_SOURCE_INSTANCES=1`, Postgres-Werte für 64 GB nach §3 (`shared_buffers`, `effective_cache_size`, `maintenance_work_mem` für HNSW, `work_mem`), S3 des Anbieters statt Garage (K7; die Dienste `objectstore*` fallen in Produktion weg, die Schlüssel kommen aus M6-06). Test: die Überlagerung ist gültig (`docker compose config` in CI), nennt keine Werte von Secrets und veröffentlicht keinen Port außer dem Proxy.
- **Umfang, PR 2:** `frontend/Dockerfile` (Build mit `npm ci` und `vite build`, Ausgabe als Dateien für den Proxy); kein Quelltext des Frontends geändert.
- **Stufe B**, 2 PRs (~250 + ~120 Zeilen [A]).
- **Abhängigkeiten:** M6-02 (Form und S3).
- **Frontend:** Build-Datei, kein Quelltext. **Überschneidung:** `docker-compose.yml` wird nur gelesen; neue Dienste der A-Reihe (A4 Import-Job, A6 Wandlung) erben die Überlagerung über ihre Namen; ein Test meldet einen Dienst ohne Eintrag in der Überlagerung. `backend/Dockerfile` bleibt unverändert (A4 ändert es für GDAL).

### M6-04 — Proxy, TLS, Domain, öffentliche Adressen

- **Ziel:** ein Ursprung für Frontend, `api`, `tiler` und Ergebnis-Links; M5-25 im Betrieb.
- **Umfang:** Konfiguration des Proxys (Empfehlung §4.7) unter `deploy/proxy/`: `/` statische Dateien des Frontends; dieselben Pfade wie `vite.config.ts` an `api` bzw. `tiler`, darunter `/datasets/`, `/sitemap.xml`, `/sitemaps/`, `/robots.txt`; automatisches TLS; HSTS, `X-Content-Type-Options`, `Referrer-Policy`, CSP zuerst nur berichtend (die erzwungene CSP verlangt `adr/0034` §9 T3 vor dem ersten Key, M5-45); Kompression; Cache-Kopfzeilen der Kacheln vom `tiler` unverändert durchreichen. `EARTHX_PUBLIC_URL`, `EARTHX_TILER_URL` und `S3_PUBLIC_ENDPOINT` auf die öffentlichen Adressen. Access-Log ohne volle IP (gekürzt) und mit Frist (F10).
- **Gleichlauf-Test:** die Pfade des Proxys und die Schlüssel von `proxy` in `vite.config.ts` sind dieselbe Menge. Fügt eine Aufgabe der A-Reihe eine Route hinzu (A3 Kartenbild, A4 MVT), wird der Test rot, bis der Proxy sie kennt.
- **Stufe B**, 1 PR (~200 Zeilen).
- **Abhängigkeiten:** M6-03; Domain (F7).
- **Frontend:** nein. **Überschneidung:** neue Pfade der A-Reihe (nur über den Test).

### M6-05 — Server einrichten und härten

- **Ziel:** ein reproduzierbar eingerichteter Server, den Otto ohne Vorwissen wieder aufsetzen kann.
- **Umfang:** Installation des dedizierten Servers über das Rettungssystem des Hosters mit RAID 1 (mdadm); `deploy/setup.sh` (Benutzer ohne Root, nur SSH-Schlüssel, Firewall auf dem Rechner: eingehend nur 22 eingeschränkt, 80, 443; automatische Sicherheitsupdates; Docker aus dem Paketquellen-Repo des Herstellers; Swap; Zeitsynchronisation); Sperre ausgehender Verbindungen in private Netze und an Metadaten-Adressen auf Netzebene (nftables, Kette `DOCKER-USER`) als erster Teil von B8 Stufe 2 ohne Code; zwei Klone des Repos (Betrieb und Harvest, M6-10); `docs/betrieb.md` als Handbuch (Einrichten, Neustart, Update, Wiederherstellen, Rotation, Notfall).
- **Stufe B**, 1 PR. **Ausführung durch Otto** (Konto, Zahlung, DNS).
- **Abhängigkeiten:** M6-02, F1, F3.
- **Frontend:** nein. **Überschneidung:** keine.

### M6-06 — Secrets und Konfiguration

- **Ziel:** alle Werte, die nicht ins öffentliche Repo dürfen, an genau einer Stelle, mit Notfallkopie und Rotation.
- **Umfang:** Empfehlung §4.5: `.env` und Schlüsseldateien nur auf dem Server (Rechte 0600, Besitzer Dienstbenutzer); `.env.prod.example` im Repo nur mit Namen; ein Prüfskript, das vor dem Start fehlende oder leere Pflichtwerte meldet, ohne Werte auszugeben; Liste aller Secrets mit Zweck, Ort, Rotation (Postgres, S3-Dienstschlüssel je Prozess, Schlüssel der Sicherung, Zugang für das Deployment, GitHub-Zugang des Harvest nach F12, Token der Überwachung); Notfallkopie offline bei Otto.
- **Stufe B**, 1 PR. Secrets im Betrieb sind „nie ohne Otto“ (Projektplan §1.1): Otto legt jeden Wert selbst an.
- **Abhängigkeiten:** M6-05, F8.
- **Frontend:** nein. **Überschneidung:** keine.

### M6-07 — Deployment aus `main`

- **Ziel:** jeder Merge in `main` kommt nach grüner CI auf den Server, mit Rückweg.
- **Umfang, PR 1:** Workflow baut die Images (`app`, `search`, Frontend) nach grüner CI auf `main`, schiebt sie nach GHCR, pinnt sie per Digest, erzeugt eine Herkunftsbescheinigung (Build-Provenienz).
- **Umfang, PR 2:** Deploy-Schritt in einer GitHub-Umgebung `production` (Freigabe nach F5): auf dem Server per SSH mit einem Schlüssel, der nur ein festes Skript ausführen darf (`deploy/release.sh <digest>`): Images holen, `pgstac-migrate` und `catalog-load` als Einmal-Läufe, dann `up -d`, Health-Checks abwarten, bei Fehler die vorige Fassung zurück. Nie aus Pull-Requests aus Forks, kein `pull_request_target`.
- **Stufe B**, 2 PRs. **Erlaubnis für `.github/workflows/` nötig** (F5); `ci.yml` bleibt unverändert, der Workflow ist neu.
- **Abhängigkeiten:** M6-03 bis M6-06.
- **Frontend:** nein. **Überschneidung:** `.github/` (die A-Reihe ändert dort nichts, soweit geplant).
- **Nachtrag M6-05 (30.11.2026):** zwei Prüfschritte nach dem ersten Start auf dem Server, vor dem ersten Harvest-Lauf: `SHOW data_checksums` = `on` (`adr/0042` §5.2; sonst Volume leeren und neu anlegen) und O-M1, P1/P2 mit `cop-dem-glo-30` über `measure-tiles` (`adr/0042` §4.3, spätestens M6-13). Einzelheiten: `docs/plans/m6/m6-05-server-einrichten.md` §6.1, §6.2.
- **Nachtrag M6-06 (01.12.2026):** `deploy/release.sh` ruft vor `up -d` `deploy/check-secrets.sh` auf und bricht bei Exit-Code ≠ 0 ab; die Images kommen in `compose.env` oder über die Umgebung von `release.sh` (die Umgebung gewinnt). Der Deploy-Schlüssel steht als S10 in `docs/betrieb.md` §9.1. M6-08, M6-09 und M6-10 tragen ihre Secret-Dateien in `SECRET_FILES` des Skripts ein (`docs/plans/m6/m6-06-secrets.md` §5).
- **Nachtrag M6-07 (01.12.2026):** umgesetzt in zwei PRs (`docs/plans/m6/m6-07-deployment.md`). **Für M6-08 und M6-10:** Compose mit `--env-file /etc/earthx/secrets/compose.env --env-file /var/lib/earthx/release/current.env` (M3 = 1, `docs/betrieb.md` Kopf); ein Deploy hält `/run/lock/earthx.lock` exklusiv und wartet bis 30 min auf einen Harvest-Lauf oder eine Sicherung, umgekehrt warten diese bzw. regeln selbst, ob sie warten. **Für M6-09:** Alarm bei einem Deploy mit Exit ≠ 0 (Job `deploy` rot, `history.log`, Journal `earthx-release`); `dumps/` und `last.log` unter `/var/lib/earthx/release` beim Plattenplatz mitzählen. **Für M6-08:** der lokale Dump vor Migrationen ersetzt die Sicherung nicht.

### M6-08 — Backups und Wiederherstellung

- **Ziel:** nach Verlust des Servers ist der Katalog samt gelisteter Einträge in Stunden zurück, nicht nach einer Neuernte von Tagen (`adr/0033` §14).
- **Umfang:** Empfehlung §4.4: nächtlicher `pg_dump -Fc` mit `pg_dumpall --globals-only`, auf dem Server mit age verschlüsselt, zu einem zweiten Anbieter mit Object Lock (30 Tage); Objektspeicher nach F9 (Empfehlung: kein Backup der Nutzdaten, Haltbarkeit beim verwalteten S3); pgBackRest mit WAL erst mit Konten und Keys in Teil 2; monatlicher Wiederherstellungstest in einen Wegwerf-Container mit Zählung der Zeilen und `catalog-load` gegen die Kopie; Alarm, wenn die letzte Sicherung älter als 26 h ist (über M6-09).
- **Stufe B**, 1–2 PRs.
- **Abhängigkeiten:** M6-05, M6-06, F9.
- **Frontend:** nein. **Überschneidung:** neue Migrationen der A-Reihe laufen im Restore-Test mit; kein Code der A-Reihe geändert.

- **Nachtrag M6-05 (30.11.2026, J3):** Die Sicherung hält während des ganzen Laufs die gemeinsame Sperre geteilt: `flock -s /run/lock/earthx.lock <sicherung>`. Solange sie gehalten ist, startet der Server nach einem Update nicht neu (`docs/plans/m6/m6-05-server-einrichten.md` §3.6).
- **Nachtrag M6-08 (01.12.2026):** Plan `docs/plans/m6/m6-08-sicherung.md` (N1–N7 = 1). Zwei PRs: PR 1 nächtliche Sicherung, PR 2 Restore-Test und Wiederherstellung. **Folge für M6-07:** `pg_restore` allein spielt den lokalen Dump vor einer Migration nur durch einen Nebeneffekt von `postgis_topology` ein; der Rückweg nimmt den Weg über SQL mit `search_path` (Plan §3a, §10). `release.sh` könnte später `earthx-backup backup` statt eines eigenen Dumps aufrufen; Entscheidung nach dem Merge beider.

### M6-09 — Überwachung und Alarme

- **Ziel:** Otto erfährt von Ausfall, voller Platte, abgelaufenem Zertifikat, ausgebliebenem Takt, Harvest oder Backup, bevor Nutzer es tun.
- **Umfang:** Empfehlung §4.8: Prüfung von außen (Erreichbarkeit, Zertifikat), Herzschläge aus Takt, Harvest-Lauf und Sicherung, Kennzahlen des Rechners und von Postgres mit Schwellen, Zustand von RAID und Platten (SMART); Alarm an Otto (Weg nach F10). Logs: Rotation und Frist nach F10.
- **Stufe B**, 1–2 PRs.
- **Abhängigkeiten:** M6-05, F10.
- **Frontend:** nein. **Überschneidung:** keine; `/health` der Prozesse wird nur gelesen.
- **Nachtrag M6-09 (01.12.2026):** umgesetzt nach `docs/plans/m6/m6-09-ueberwachung.md` (Otto P1–P10). **Für M6-10:** den Harvest-Lauf mit `earthx-heartbeat harvest start` beginnen und mit `earthx-heartbeat harvest ok` bzw. `fail --body <datei>` beenden (S9c `monitoring/harvest_heartbeat_url`, leer = aus; Check `harvest` beim Dienst legt M6-10 an). Den Takt prüft der Wächter schon an `earthx_schedule_run` (P5 = 1).

### M6-10 — Takt und Harvest auf dem Server

- **Ziel:** Takt, Ernte, Linkprüfung, Anzeige-Prüfung (Proben aus `adr/0039`), Kandidaten, Register und Freigabe nach Regeln laufen ohne Ottos PC; der PR je Lauf entsteht und wird nach den Regeln von M5-67 gemergt.
- **Umfang, PR 1:** Takt mit `EARTHX_HARVESTER_SCHEDULE=on` (schon gebaut, nur Wert); `deploy/harvest-cycle.sh` als Linux-Gegenstück von `scripts/harvest-cycle.ps1` mit denselben Schritten über dieselben Compose-Dienste, Ausgaben nach `/var/lib/earthx/ausgaben/<Tag>_<Zeit>/` außerhalb des Repos; läuft im eigenen Harvest-Klon (nie im Klon des Betriebs, weil der Lauf Branches wechselt); Zeitgeber nach F13 mit Sperre, damit nie zwei Läufe gleichzeitig laufen; Herzschlag an M6-09. **Gleichlauf-Test:** beide Skripte rufen dieselben Compose-Dienste in derselben Reihenfolge auf; fügt die A-Reihe einen Schritt in `harvest-cycle.ps1` hinzu (A3 Probe, A4 Import), wird der Test rot.
- **Umfang, PR 2:** Git-Weg nach F12 (Empfehlung: GitHub-App nur für dieses Repo, Rechte `contents` und `pull_requests`, Branches `harvest/*`; Merge nur nach den vier Pflicht-Checks wie heute); Erstbefüllung nach F14; Ende des Doppelklicks nach F13.
- **Stufe B**, 2 PRs (~350 + ~200 Zeilen [A]).
- **Abhängigkeiten:** M6-06, M6-07, F12, F13, F14.
- **Frontend:** nein. **Überschneidung:** `discovery` wird nicht geändert, nur über Compose aufgerufen; die Schrittliste in `harvest-cycle.ps1` (A2 hat den Schritt „Anzeige“ eingefügt, A3/A4 fügen voraussichtlich weitere ein) über den Gleichlauf-Test.

- **Nachtrag M6-05 (30.11.2026, J3):** Der Harvest-Lauf hält die gemeinsame Sperre geteilt, solange er läuft: `flock -s /run/lock/earthx.lock <lauf>`; damit startet der Server nach einem Update nicht mitten im Lauf neu. Die eigene Sperre gegen zwei gleichzeitige Läufe bleibt Sache von M6-10 (`docs/plans/m6/m6-05-server-einrichten.md` §3.6).
- **Nachtrag M6-10 (02.12.2026):** umgesetzt in zwei PRs nach `docs/plans/m6/m6-10-harvest-server.md` (Otto R1–R11). PR 1 Lauf auf Linux ([#503](https://github.com/oscipal/earthX/pull/503)), PR 2 Git-Weg über eine eigene GitHub-App und der Pflicht-Check „Harvest data paths“. `scripts/harvest-cycle.ps1` bleibt bis zum Go-Live unverändert (R10); die Umstellung auf den Probelauf, F14, die App und die Rulesets sind Go-Live-Schritte in `docs/betrieb.md` §10.5. R12 = 2 (kein Recht *Checks*, öffentliches Repo; Rückweg R12 = 1). O13 erwartet erfüllt (nur Ereignisse des `GITHUB_TOKEN` starten keine Workflows); beides bestätigt der erste Lauf.

### M6-11 — Ausgehende IP und Höflichkeit

- **Ziel:** Betreiber der Quellen erkennen EarthX, erreichen den Betreiber und sehen eine gleichbleibende Adresse; kein Limit eines Anbieters wird umgangen.
- **Umfang:** Empfehlung §4.6: feste IPv4 (und IPv6) des Servers mit Reverse-DNS auf den Namen der Plattform; Infoseite `/about/crawler` (statisch über den Proxy): was EarthX abruft, Abstand je Host, `robots.txt` im Harvest, wie man sperrt oder Grenzen meldet, Kontakt über eine Funktionsadresse oder ein Formular (kein Name einer Person, `adr/0033` §14 „Kontaktweg für Anbieter“); `EARTHX_USER_AGENT` mit Link auf diese Seite; Regel im Handbuch: eine Ausgangs-IP für alles, keine Rotation, keine weiteren IPs, um Grenzen zu verteilen.
- **Stufe B**, 1 PR.
- **Abhängigkeiten:** M6-05, F11.
- **Frontend:** nein (statische Seite des Proxys). **Überschneidung:** keine; `gateway` bleibt unverändert, der `User-Agent` ist ein Wert.

### M6-12 — Öffentlicher Betrieb: Rechtstexte und Grenzen je IP

- **Ziel:** die Voraussetzungen für das erste öffentliche Deployment (`m5-27-abnahme.md` §15.4, Log 20.09.2026).
- **Umfang:** Stufe C: Liste der Pflichten mit Quellen (Impressum nach DDG §5, Datenschutzerklärung, AV-Vertrag mit dem Hoster, AGPL §13 Quellcode-Link, Nominatim/ODbL, Copernicus-Attribution, Nutzungsbedingungen, Esri-Basiskarte laut UI-02); Texte schreibt bzw. prüft Otto mit Rechtsrat. Danach Stufe B: Seiten statisch über den Proxy, ein Link je Seite im App-Rahmen des Frontends; Grenzen je IP am Proxy für Suche, Kacheln, Coverage und Processing; Sperre bzw. Freigabe nach F6.
- **Stufe C, dann B**, 1–2 PRs.
- **Abhängigkeiten:** M6-04, F6, Rechtsrat.
- **Frontend:** **ja**, ein kleiner Eingriff in den App-Rahmen (Links). **Überschneidung:** App-Rahmen im Frontend, den A3/A4 um Ebenen erweitern; nur eine Zeile mit Links, in einem eigenen PR nach Absprache über die Reihenfolge.

### M6-13 — Abnahme Teil 1

- **Ziel:** Belege je Kriterium aus §9.1, Auswertung nach Projektplan §3.5.
- **Stufe C**, 1 PR. **Frontend:** nein.
- **Nachtrag 03.12.2026 (Entscheid Otto): geteilt.**
  - **M6-13a — Go-Live-Anleitung** (jetzt, ohne Server): `docs/go-live.md`, eine geordnete Anleitung aus `docs/betrieb.md` §10–§10.5 und den Plänen M6-03 bis M6-12, mit Vorbedingungen und Fristen, offenen Prüfpunkten am Server und dem Beleg je Kriterium aus §9.1 (Antworten Otto G1–G10). Stufe C, 1 PR.
  - **M6-13b — Abnahme Teil 1** (am Server, nach dem Go-Live): Belege nach `docs/go-live.md` §5 sammeln und auswerten; dazu der `local-check` mit gitleaks über die ganze History (G9 = 2: Image per Digest, Compose-Datei, `docker compose run --rm --no-deps`, Ausgabe nur Zahl der Funde und Regel-IDs). Die Abnahme geht mit aktiver Zugangssperre (§9.1 Punkt 10, erste Variante; G7 = 1); das Aufheben der Sperre ist Phase P7 der Anleitung. Stufe C, 1 PR.

---

## 6. Teil 2 — Aufgaben (nach Teil 1 und nach der A-Reihe)

| Nr. | Aufgabe | Stufe | PRs | hängt ab von | FE |
|---|---|---|---|---|---|
| **M6-14** | Datenschutzprüfung | C | 1 | — (gestartet 03.12.2026) | nein |
| **M6-15** | ADR „Identität und Konten“ | C | 1 | — (parallel zu M6-14, gestartet 03.12.2026) | nein |
| **M6-16** | Logs ohne Kennungen, Fristen; *Nachtrag 05.12.2026:* E1–E4, E6, E9 aus M6-14, Plan `docs/plans/m6/m6-16-logs-ohne-kennungen.md` (PR 1 Logs, PR 2 Fristen) | B | 2 | M6-14 | nein |
| **M6-17** | Login und Konten im Backend | B | 2 | M6-15 | nein |
| **M6-17a** | *Nachtrag M6-17a (05.12.2026):* Identity-Provider im Betrieb (= PR 0 aus `adr/0043` §10): Keycloak, Datenbank, Proxy, Firewall, Sicherung, Wächter, Dependabot, Probebetrieb | B | 1 | M6-15 | Theme |
| **M6-17b** | *Nachtrag M6-17a (05.12.2026):* `identity`, Routen `/account/…`, Jobs am Konto (= PR 1 und PR 2 aus `adr/0043` §10); ersetzt die Zeile M6-17. Offener Punkt (F2 = 2, Otto 05.12.2026): größere Blacklist aus SecLists, auf die Mindestlänge des Realms (12) gefiltert, Quelle, Fassung und Lizenz im Plan. Offener Punkt (F14 = 1, Otto 07.12.2026): Hinweis an die alte Adresse nach `UPDATE_EMAIL` aus der App. Der Mailversand der App ist ein neuer ausgehender Weg und braucht vorher Ottos Freigabe in `KLAERUNGEN.md` B8; M6-17b legt ihn als Frage mit Optionen vor und baut ihn nicht ohne Freigabe. *Nachtrag 08.12.2026:* Plan `docs/plans/m6/m6-17b-konten-backend.md`, Antworten A1–A14; Mail der App als I15 freigegeben (KLAERUNGEN B8); PR 1 (`identity`) als [#542](https://github.com/oscipal/earthX/pull/542), PR 2 (Jobs am Konto) danach | B | 2 | M6-17a | nein |
| **M6-18** | Login im Frontend | B | 1 | M6-17 | **ja** |
| **M5-44** | Registry für Keys, Schloss (`adr/0034` §10) | B | 1 | M6-15 | **ja** |
| **M5-45** | Ablage der Keys, an Konto gebunden, CSP | B | 2 | M5-44, M6-17 | **ja** |
| **M5-46** | `gateway`: Nachweis nur an Key-Hosts | B | 1–2 | M5-45; Messpunkte M1–M3 von Otto | nein |
| **M5-47** | Kacheln mit Key, erster CDSE-Datensatz | B | 2 | M5-45, M5-46 | ja (Schloss, Status) |
| **M5-48** | Jobs mit Key | B | 1–2 | M5-47 | nein |
| **M6-19** | API für Bänder mit gemessenem Look | B | 1 | A-Reihe fertig | nein |
| **M6-20** | Abnahme M6 | C | 1 | alle oben, F16 | nein |
| **M6-22** | Frist für die Ausgaben des Harvest-Laufs (E10 aus M6-14: 90 Tage per Timer, jüngster erfolgreicher Lauf bleibt; Postfach der Funktionsadresse als Entwurf im Handbuch, R25 an den Anwalt) | B | 1 | M6-10, M6-14 | nein |

**Nachtrag 05.12.2026 (Otto, L1 und D7 in M6-16):** M6-21 (E7 aus M6-14, Jobliste im Browser) bekommt keine eigene Zeile, sondern geht in M6-18 auf. Die Teilung von M6-17 in M6-17a und M6-17b trägt [#525](https://github.com/oscipal/earthX/pull/525) ein.

**Summe Teil 2:** 7 eigene Aufgaben (8–9 PRs) und M5-44 bis M5-48 (7–9 PRs). Die Nummern M5-44 bis M5-48 bleiben, weil `adr/0034` §10 und die Pläne sie so nennen [A].

**Nachtrag 03.12.2026 (Otto):** M6-14 und M6-15 laufen vorgezogen und parallel, ohne auf M6-13b und die A-Reihe zu warten; M6-15 nimmt Befunde aus M6-14 nachträglich auf. M6-16 bis M6-18 und M5-44 bis M5-48 werden gebaut, sobald die A-Reihe Plätze frei lässt; M6-16 berührt `gateway` und wird mit der A-Reihe abgestimmt. M6-19 bleibt nach der A-Reihe. Die Wiedervorlage ECC liegt nicht mehr in M6-14/M6-15, sondern vor der Bestellung (`adr/0042` §5.5, Nachtrag M6-13a; `docs/go-live.md` V11).

### M6-14 — Datenschutzprüfung

- **Ziel:** Bestand aller personenbezogenen Daten mit Zweck, Ort, Frist und Rechtsgrundlage, bevor Konten und Keys dazukommen (`adr/0034` F9: Rechtsrat und Datenschutz-Folgenabschätzung vor dem öffentlichen Betrieb mit Keys).
- **Umfang:** IP-Adressen (Proxy-Log, Grenzen je IP), AOIs in Rezepten, Queue, `recipe.json`, Permalinks, Suchanfragen, `gateway_path` mit Kennungen (Szenen-IDs verraten Ort und Zeit), Request-IDs, Konten und Keys; Verzeichnis der Verarbeitungstätigkeiten; Entwurf der Folgenabschätzung; Liste der Auftragsverarbeiter (Hoster, Backup-Ziel, Überwachung, E-Mail für Alarme); Befunde als Aufgaben (mindestens M6-16).
- **Stufe C**, 1 PR, `architect` oder Opus hoch. **Frontend:** nein. **Überschneidung:** keine.

### M6-15 — ADR „Identität und Konten“

- **Ziel:** die offenen Entscheidungen aus Projektplan M6 (Identity-Provider, Registrierungspflicht, Kontingente Free) und `adr/0034` §10 (Bindung der Sitzung an ein Konto) als ADR mit Optionen.
- **Umfang:** OIDC selbst betrieben oder verwaltet (EU), Anmeldung nur für Keys und Processing oder für alles, Sitzungsmodell (`HttpOnly`-Cookie wie `adr/0034`), Konto löschen, Audit-Log, Rollen (Otto als Betreiber), Freigabe-Oberfläche mit Anmeldung (`adr/0033` §14 A3); Instanzschlüssel aus einem KMS oder einer Datei auf dem Server (`adr/0034` F2).
- **Stufe C**, 1 PR, `architect`. **Frontend:** nein.

### M6-16 — Logs ohne Kennungen

- **Ziel:** „kein personenbezogenes Datum in Logs“ (Abnahme des Projektplans M6) für die Befunde aus M6-14.
- **Umfang:** `gateway_path` durch Host plus gekürzten Pfad bzw. Hash ersetzen, Frist je Log, Fangwert-Test wie `adr/0034` §5.5.
- **Stufe B**, 1 PR. **Frontend:** nein. **Überschneidung:** `gateway` — deshalb nach der A-Reihe.
- **Nachtrag 05.12.2026:** Umfang nach M6-14 §6 und `adr/0043` §10, Plan `docs/plans/m6/m6-16-logs-ohne-kennungen.md`. PR 1 „Logs“: Kennungen in Pfaden als Platzhalter in Backend und Proxy mit einer Regel (E1), `gateway_path` nur im Harvest, sonst HMAC mit Tagesschlüssel, pseudonym, nicht anonym (E2), Request-ID nur in eigener Form (E3), Fangwert-Test. PR 2 „Fristen“: Caches löschen, Schlüssel der Ortssuche als HMAC (E4), Frist des Dumps vor Migrationen (E6), Herzschläge ohne Kennungen (E9). 2 PRs.

### M6-17, M6-18 — Login und Konten

- **M6-17 (Backend):** Modul `identity` mit Prüfung signierter Token (OIDC), Tabellen `user`, `audit_log` in eigenem Schema mit eigener Rolle (`architekturplan.md` 10), Sitzung, Konto löschen; Routen in `api`; Tests mit Fixture-IdP; vor dem ersten Konto die Sicherung mit WAL (F9). Stufe B, 2 PRs, Planung und Review mit Opus (Projektplan M6: „nie nur Sonnet“).
- **M6-18 (Frontend):** Anmelden, Abmelden, Konto-Seite mit Löschen, Status der Keys. Stufe B, 1 PR. **Frontend: ja.**

### M5-44 bis M5-48 — Schlüssel der Nutzer

Wie `adr/0034` §10, mit den Ergänzungen für M6 aus derselben Stelle: Sitzung an das Konto gebunden (beim ersten Login übernimmt das Konto die Zeilen der Sitzung, auf Bestätigung), Instanzschlüssel nach M6-15, Audit der Key-Nutzung (Zeitpunkt, Anbieter, nie Inhalt), Grenzen je Nutzer, Folgenabschätzung aus M6-14 vor dem ersten fremden Key. Messpunkte M1–M3 macht Otto vor M5-46 (`adr/0034` §14). Der Egress-Proxy mit Key-Hosts (`adr/0034` T8) hängt an F16.

**Nachtrag 08.12.2026 (M5-44, `adr/0043` I7 = 1, R6 = 1 in `plans/m5/m5-44-registry-schloss.md`):** Die Übernahme der Sitzungszeilen beim ersten Login entfällt: Keys gibt es nur mit Konto, an Konto und Gerät gebunden (Bindung V1), keine anonymen Zeilen. Der Instanzschlüssel ist eine Datei unter den Secrets des Servers (I6 = 1). Neu vor M5-45: **M6-28**, Recherche der Key-Arten von CLMS und AWS (Requester Pays), Stufe C (Otto, 08.12.2026, R1 = 1).

**Nachtrag 05.12.2026 (M6-17a F10 = 1, [#525](https://github.com/oscipal/earthX/pull/525)):** Die Seiten des IdP unter `/auth/` bekommen eine eigene CSP am Proxy: Hashes der festen Inline-Teile von Keycloak, `'unsafe-hashes'` für die festen Handler, ein überschriebenes `template.ftl` im Theme `earthx` für das Skript mit Wert je Sitzung; die Probe aus M6-17a misst die Hashes bei jedem Update. Frist nach `adr/0043` T17: erzwungen spätestens vor Stufe 3 (Öffnung), mit M5-45 oder M6-18, was zuerst kommt; keine Voraussetzung für Stufe 2 (`accounts`). Befund im Plan M6-17a §7a F10.

### M6-19 — API für Bänder mit gemessenem Look

- **Ziel:** `adr/0041` Punkt 3: Eine Kachel nur mit `asset` zeigt auch Bänder mit gemessenem Look (Sentinel-2 `blue`, Sentinel-1 `vh`), Bereich aus der Statistik der Szene mit Cache (Statistik-Cache aus `adr/0006`).
- **Stufe B**, 1 PR. **Frontend:** nein. **Überschneidung:** Kachelroute (`api/tiler.py`, `api/standard_look.py`) — deshalb nach der A-Reihe.

### M6-20 — Abnahme M6

- Belege je Kriterium aus §9.2 und, je nach F16, aus der Abnahme des Projektplans (Lasttest, externer Python-Client, keine personenbezogenen Daten in Logs). **Stufe C**, 1 PR.

---

## 7. Überschneidungen mit A3–A11

Was die A-Reihe ändert, nach `adr/0039` §10.2 [P] und dem Plan von A2 [P]:

| Bereich | A-Reihe | Teil 1 | Umgang |
|---|---|---|---|
| Kachelroute (`api/tiler.py`, Reader) | A3 (`readers/mapimage.py`, Route), A4 (MVT-Route), A7 (Vektor-Dienste im `tiler`) | **nicht berührt** | M6-19 erst in Teil 2 |
| `gateway` | A3 (Abruf von Kartenbildern), A7 | **nicht berührt** | Egress nur auf Netzebene (M6-05); Logs in M6-16 |
| `discovery` | A2 (gemergt), A3 Probe WMS/WMTS, A4 Import, A6 | **nicht berührt** | M6-10 ruft nur Compose-Dienste auf |
| Frontend-Quelltext | A3 Ebene „Map image“, A4 Vektor-Ebene, A5 | nur M6-12 (eine Zeile Links im App-Rahmen) | eigener kleiner PR, zeitlich abgestimmt |
| `vite.config.ts` (Pfade) | neue Pfade aus A3, A4 | gelesen vom Gleichlauf-Test M6-04 | Test zeigt fehlende Proxy-Regel |
| `scripts/harvest-cycle.ps1` | A2 Schritt „Anzeige“ (gemergt); A3/A4 voraussichtlich weitere | gelesen vom Gleichlauf-Test M6-10 | Test zeigt fehlenden Schritt im Linux-Lauf |
| `docker-compose.yml` | A2 `harvest-display`; A4/A6 voraussichtlich Dienste, Mounts | nur gelesen; Überlagerung `compose.prod.yaml` | Test meldet Dienst ohne Eintrag |
| `backend/Dockerfile` | A4 (GDAL/`ogr2ogr` im Image) | **nicht berührt** | M6-07 baut, was auf `main` liegt |
| Migrationen | A1 (042), A2 (043), weitere | nicht berührt | Restore-Test M6-08 spielt sie mit |
| Objektspeicher | A4/A6 legen `display/{dataset}/{fassung}/` mit Frist 30 Tage an | Bucket-Regeln beim Anbieter (M6-03, M6-06) | Lebenszyklusregel `display/` 31 Tage wie lokal; Größe §3 |
| `display_rules.yaml` (`paid_offer`) | A1 | nicht berührt | `true` setzt erst eine Aufgabe mit Bezahlangebot (F16) |

**Ergebnis [A]:** Teil 1 ändert keinen Python- oder TypeScript-Code der Module. Konfliktstellen sind zwei Listen (Pfade, Schritte), die Tests absichern, und eine Zeile im App-Rahmen.

---

## 8. Reihenfolge

```mermaid
flowchart LR
  F[Antworten F1-F17] --> M01[M6-01 Messung]
  F --> M02[M6-02 ADR Betrieb]
  M01 --> M02
  M02 --> M03[M6-03 Compose und Frontend-Image]
  M02 --> M05[M6-05 Server]
  M03 --> M04[M6-04 Proxy TLS]
  M05 --> M06[M6-06 Secrets]
  M04 --> M07[M6-07 Deployment]
  M06 --> M07
  M05 --> M08[M6-08 Backups]
  M06 --> M08
  M05 --> M09[M6-09 Ueberwachung]
  M05 --> M11[M6-11 Ausgehende IP]
  M07 --> M10[M6-10 Takt und Harvest]
  M04 --> M12[M6-12 Oeffentlicher Betrieb]
  M08 --> M13a[M6-13a Go-Live-Anleitung]
  M09 --> M13a
  M10 --> M13a
  M11 --> M13a
  M12 --> M13a
  M13a --> GL[Go-Live am Server]
  GL --> M13b[M6-13b Abnahme Teil 1]
  S[Start 03.12.2026] --> M14[M6-14 Datenschutz]
  S --> M15[M6-15 ADR Identitaet]
  M14 -.->|Befunde nachtraeglich| M15
  M14 --> M16[M6-16 Logs]
  AP[A-Reihe laesst Plaetze frei] -.-> M16
  AP -.-> M17[M6-17 Login Backend]
  AP -.-> K44[M5-44]
  AR[A3-A11 fertig] --> M19[M6-19 API Look]
  M15 --> M17[M6-17 Login Backend]
  M17 --> M18[M6-18 Login Frontend]
  M15 --> K44[M5-44]
  K44 --> K45[M5-45]
  M17 --> K45
  K45 --> K46[M5-46] --> K47[M5-47] --> K48[M5-48]
  K48 --> M20[M6-20 Abnahme M6]
  M16 --> M20
  M18 --> M20
  M19 --> M20
  M13b --> M20
```

Parallel möglich [A]: M6-03 neben M6-05; M6-08, M6-09, M6-11 nebeneinander nach M6-05; M6-12 (Teil C) jederzeit nach F6. Der kritische Pfad von Teil 1 ist M6-02 → M6-05 → M6-06 → M6-07 → M6-10.

**Nachtrag 03.12.2026 (Otto):** M6-13 ist geteilt: M6-13a (Go-Live-Anleitung, jetzt) und M6-13b (Abnahme am Server nach dem Go-Live). M6-14 und M6-15 starten vorgezogen und parallel (Kante `S`); gestrichelt: M6-15 nimmt Befunde aus M6-14 nachträglich auf, M6-16 bis M6-18 und M5-44 bis M5-48 warten auf freie Plätze neben der A-Reihe, nicht auf deren Ende. M6-19 bleibt nach der A-Reihe.

---

## 9. Abnahme (Vorschlag)

### 9.1 Teil 1

1. Die Plattform läuft auf dem Server unter der Domain mit gültigem TLS; alle Pfade aus `vite.config.ts` gehen über einen Ursprung (Gleichlauf-Test grün).
2. `/sitemap.xml` und `/robots.txt` nennen die öffentliche Adresse; eine Seite unter `/datasets/` liefert gültiges JSON-LD.
3. Ein Merge in `main` kommt ohne Handgriff (oder nach F5 mit einer Freigabe) auf den Server; ein absichtlich roter Release fällt auf die vorige Fassung zurück.
4. Der Takt lief sieben Tage ohne Eingriff; „Last checked“ zeigt das Datum.
5. Ein Harvest-Lauf auf dem Server mit Anzeige-Prüfung erzeugte einen PR und wurde nach den Regeln von M5-67 gemergt; Ottos PC war nicht beteiligt.
6. Eine Wiederherstellung aus der Sicherung in einen leeren Container gelang; Zeilenzahlen stimmen; RPO und RTO sind gemessen.
7. Ein absichtlich gestoppter Dienst, ein ausgebliebener Herzschlag und eine fast volle Platte lösten je einen Alarm bei Otto aus.
8. Kein Secret im Repo, in Logs der Actions oder im PR (Secret-Scan grün); die Liste aus M6-06 ist vollständig.
9. Ausgehende Anfragen kommen von einer festen Adresse mit Reverse-DNS; die Infoseite ist erreichbar; Verbindungen in private Netze sind gesperrt (Test vom Server).
10. Nach F6: entweder Zugangssperre aktiv, oder Rechtstexte, Quellcode-Link und Grenzen je IP sind live.

### 9.2 Teil 2

1. Datenschutzprüfung liegt vor; jeder Befund ist behoben oder von Otto zurückgestellt.
2. Login über OIDC; Konto löschen entfernt Konto, Sitzung und Keys.
3. M5-44 bis M5-48 nach ihren Abnahmen in `adr/0034`; Fangwert-Test über Kachel, Job, Fehler und Abbruch grün.
4. Logs enthalten keine Kennungen aus `gateway_path` und keine volle IP (Test).
5. Eine Kachel nur mit `asset` zeigt ein Band mit gemessenem Look.

---

## 10. Kosten je Monat

Netto, laufend je Monat, nach Ottos Antworten (F1 = 2, F3, F17 = 1). Jede Zeile **S** mit dem Stand der Quelle; Summen **A**. **Preise vor der Bestellung auf hetzner.com bzw. beim jeweiligen Anbieter prüfen.**

| Posten | Wahl | €/Monat | Stand der Quelle |
|---|---|---|---|
| Server | Hetzner Dedicated AX-Klasse (z. B. AX42), 8 Kerne, 64 GB ECC, RAID 1 | **46–57** | S: trackvps.com/hetzner-cloud-pricing, bex.co vom 17.09.2026, sideship.moritarot.com (Angabe Otto, gelesen 30.11.2026); widerspricht dem Treffer „AX42-1 187,30 €“ aus §4.1 |
| Platten ≥ 1 TB NVMe je Platte | falls das Grundmodell kleinere Platten hat: Aufpreis | **offen** | nicht recherchiert (O1) |
| Feste IPv4 | eine | 0–0,50 | S, Vorwissen: beim dedizierten Server eine IPv4 inklusive; prüfen |
| Objektspeicher | Hetzner Object Storage, Grundpreis inkl. 1 TB und 1 TB Ausgang | 6,49 | Preisseite laut Treffer 30.11.2026 (Pressemitteilung 12/2024 nannte 4,99) |
| Sicherung | Backblaze B2, ~0,1 TB × 6,95 $ | ~0,70 $ | Treffer Oktober 2026 |
| Überwachung | Gratis-Stufe eines externen Dienstes; Beszel auf dem Server | 0 | Seiten undatiert |
| Images | GHCR für ein öffentliches Repo | 0 [S, Vorwissen] | — |
| Domain | eine Domain | ~1–2 [A, nicht recherchiert] | — |
| **Summe Teil 1** | | **~55–67 € plus Aufpreis Platten** | [A] |
| Mit der A-Reihe | Objektspeicher bis ~1 TB mehr (`adr/0039` §9) | +~5 | Überschreitung ~0,0067 €/TB·h laut Treffer |
| Einmalig | Einrichtungsgebühr des dedizierten Servers | **offen** | nicht recherchiert; vor der Bestellung prüfen |
| Einmalig | Messung M6-01 (`adr/0022` §8.3) mit R1, R2 und R-H (kleine Hetzner-Cloud-VM, wenige Stunden) | < 10 | Schätzung `adr/0022` (Oktober 2026) [A] |

Zum Vergleich (Fassung 1): Hetzner Cloud CCX33 mit Volume rund 165 €, CCX43 rund 300 €, AWS m7i.2xlarge rund 353 $ ohne Speicher und Ausgang (§4.1, S).

Nicht enthalten: Rechtsrat (M6-12, M6-14), Teil 2 (Identity-Provider je nach M6-15; selbst betrieben ohne Lizenzkosten [A]), Umsatzsteuer.

**Nachtrag M6-02 (30.11.2026, `adr/0042` §11):** Die Tabelle ist überholt. Neu gerechnet: Server AX42-1 97,30 €, IPv4 1,70 € [P, Otto, Konfigurator 30.11.2026], Object Storage 6,49 € [S], Sicherung bei Scaleway ~1,50 € [S, G2 = 1], Domain 0,30–1,00 € [S], Überwachung und Images 0; **Summe rund 107–108 € je Monat netto**, dazu 49 € Einrichtung einmalig. Mit der A-Reihe +5–9 € für ~1 TB mehr im Object Storage [S, widersprüchlich]. ECC (AX42-2) kostete +90 € je Monat.

---

## 11. Offene Punkte, die aus der Session nicht erreichbar sind

| # | Punkt | Belegstufe heute | Wer klärt, wie |
|---|---|---|---|
| O1 | Preis des AX-Servers (46–57 € gegen 187,30 € in den Treffern), Aufpreis für ≥ 1 TB NVMe je Platte, Einrichtungsgebühr, IPv4 und Traffic des dedizierten Servers, Preis des Object Storage | S, widersprüchlich | Otto auf hetzner.com vor der Bestellung |
| O2 | netcup nach der Erhöhung 09/2026; Frankfurter Anbieter für 8/32 und 16/64 | S, veraltet | entfällt mit F1 = 2 |
| O3 | Hetzner Object Storage: Rechte je Schlüssel getrennt nach Lesen und Schreiben, Lebenszyklus mit Präfix, Abbruch offener Multipart-Uploads, Pfad-Stil, SigV4 (`adr/0015` §9.3) | laut Otto (30.11.2026) erfüllbar: Bucket-Policy mit freigegebenen Schlüsseln (docs.hetzner.com/storage/object-storage/faq/s3-credentials), Object Lock vorhanden; laut `adr/0012` Tabelle SigV4 und Pfad-Stil ja; Lebenszyklus mit Präfix nicht geprüft | M6-03 bestätigt es mit einem Testkonto |
| O4 | Ob ein Harvest über Tausende Hosts mit den Regeln des Hosters vereinbar ist (Hetzner: „scanning … foreign IP addresses“) | S, Wortlaut nicht gelesen | Otto fragt den Support vor M6-10 |
| O5 | Latenz vom Standort des AX-Servers zu AWS `eu-central-1`, Wien, Warschau; Schwellen S1–S3 aus `adr/0022` §8.4 | Modell (M in `adr/0022` §3) | M6-01 (R-H) |
| O6 | Ob Stufe 1 der Messung aus `adr/0022` §8.2 (Ottos Rechner) gelaufen ist; im Log steht kein Ergebnis | P (Log ohne Zeile) | Otto |
| O7 | Backblaze B2: EU-Region, Preis nach den Erhöhungen 2026 | S | Otto vor M6-08 |
| O8 | pgstac: Hinweise zu Dump und Restore (Partitionen, Rollen, `search_path`) | nicht gefunden | M6-08 im Restore-Test |
| O9 | Frist für Zugriffslogs mit IP nach DSK bzw. Landesbehörden (Volltext der Orientierungshilfen) | S, nur Praxisquellen | M6-12, M6-14, Rechtsrat |
| O10 | CLOUD Act bei EU-Anbietern mit US-Tochter; AVV bei netcup, UpCloud | offen | Rechtsrat, nur falls relevant |
| O11 | Standort und AVV des externen Überwachungsdienstes | M6-09: healthchecks.io in Deutschland bei Hetzner [S]; beim Dienst keine Daten von Nutzern, AVV voraussichtlich nicht nötig [A] (`adr/0042` §6.5, Nachtrag M6-09) | M6-12, M6-14 mit Rechtsrat |
| O12 | Ob `gh attestation verify` eine Referenz per Digest annimmt | S | M6-07 |
| O13 | Ob PRs einer GitHub-App die Pflicht-Checks auslösen (Backlog „Onboarding V5, V7“) | S: Ereignisse eines App-Tokens starten Workflows, nur die des eingebauten `GITHUB_TOKEN` nicht | M6-10 PR 2 gebaut; erwartet erfüllt (das Installations-Token einer eigenen App ist nicht das `GITHUB_TOKEN`), bestätigt der erste Lauf (`docs/betrieb.md` §10.5 H8) |
| O14 | Rechtstexte (Impressum, Datenschutzerklärung, Nutzungsbedingungen), Attribution der Basiskarte (UI-02) | offen | Otto mit Rechtsrat, M6-12 |
| O15 | Primärtexte RFC 9309, 9110, 6585 | S | bei Bedarf; die Regeln sind in `gateway` schon umgesetzt (M5-18) |

**Nachtrag M6-08 (01.12.2026):** O8 in der Sitzung gemessen (`docs/plans/m6/m6-08-sicherung.md` §3a): Partitionen und Rollen gehen mit `pg_dump -Fc` und `pg_dumpall --globals-only`; `pg_restore` setzt `search_path` leer und geht bei pgstac nur durch den Nebeneffekt von `postgis_topology` (Nachtrag 02.12. in §3a des Plans), der Weg über SQL mit `search_path` `pgstac, public` geht immer. Nachprüfung mit echten Daten im `local-check` von PR 2.

**Nachtrag M6-02 (30.11.2026, `adr/0042` §11):** **O1 ist erledigt** bis auf den Preis des Object Storage (Grundpreis weiter S, über 1 TB O-K3): Preis, Platten, Einrichtung und IPv4 stehen aus Ottos Konfigurator fest (P); Traffic des Servers unbegrenzt. Neu offen sind O-K1 (Traffic zwischen Object Storage und dediziertem Server) und O-K3 (Preis je TB über 1 TB); Otto fragt bei Hetzner. O-K2 (keine Mindestlaufzeit, Kündigung 30 Tage zum Monatsende; Einrichtung je Bestellung) und O-K4 (ECC-Modelle als P belegt) sind erledigt, siehe `adr/0042` §11. **O7 entfällt:** Sicherungsziel ist Scaleway (G2 = 1). O5 ist mit M6-01 beantwortet; O-M1 und O-M2 hängen an M6-05 (O-M2 mit der Einrichtung des Resolvers); M6-13 prüft O-M2 nur nach (Otto, 30.11.2026; `adr/0042` §4.3).

**Nachtrag O4 (M6-29 F1 = 1, Otto 16.12.2026; eingetragen mit M6-30):** O4 ist beantwortet. Hetzner erlaubt Crawling, solange Gepflogenheiten und `robots.txt` eingehalten werden; das Scannen fremder IPs ist verboten und wird automatisch erkannt (`docs/plans/m6/m6-29-harvest-ohne-scan.md`, Anlass). Bedingung für den ersten Deploy mit Takt und Harvest: V1–V4 (M6-30, `docs/plans/m6/m6-30-harvest-ohne-scan-muster.md`) und V8 (M6-31, #555) sind gebaut; `docs/betrieb.md` §10.2 N4 trägt denselben Nachtrag.

Für eine zweite Runde mit Primärquellen müssten die Hosts aus §4 (Einleitung) für die Sitzung freigegeben werden.

---

## 12. Fragen an Otto

Beantwortet am 30.11.2026, siehe §12a. Die Fragen bleiben im Wortlaut der Fassung 1 stehen.

**F1 — Anbieter und Region?**
1. Hetzner Cloud (CCX) in Nürnberg oder Falkenstein, Hetzner Object Storage, Sicherung bei einem zweiten Anbieter **(Empfehlung)**
2. Hetzner Dedicated (AX) mit Hetzner Object Storage
3. netcup Root Server, S3 bei einem zweiten Anbieter
4. Ein Anbieter in Frankfurt (IONOS, UpCloud oder AWS), 1,5- bis 2,5-facher Preis

**F2 — Messung nach `adr/0022` Stufe 2 (vor der Wahl, F2 = 1 vom 30.10.)?**
1. R1 (AWS Frankfurt) und R2 (Oregon) wie entschieden, **dazu** der Kandidat aus F1 als R-H; Freigabe bis 10 € **(Empfehlung)**
2. Nur R1 und der Kandidat (R2 entfällt, weil `adr/0022` F1 die EU festgelegt hat)
3. Keine Messung; F1 ohne Zahlen (ändert `adr/0022` F2)

**F3 — Größe?**
1. 8 dedizierte vCPU, 32 GB, ≥ 0,5 TB NVMe; vergrößern nach Messwerten aus M6-09 **(Empfehlung)**
2. Gleich 16 vCPU, 64 GB
3. Kleiner mit geteilten vCPU

**F4 — Form des Deployments?**
1. Docker Compose auf der VM mit `compose.prod.yaml`, Images aus GHCR per Digest, systemd-Timer **(Empfehlung)**
2. Wie 1, dazu `docker-rollout` für `api` und `tiler` ohne Ausfall beim Deploy
3. Kamal 2
4. k3s

**F5 — Deployment aus `main`?** (braucht Ottos Erlaubnis für einen neuen Workflow unter `.github/workflows/`)
1. Automatisch nach grüner CI auf `main`; Umgebung `production` nur mit Branch-Regel `main`, ohne Freigabe von Hand; Rückweg per Digest **(Empfehlung)**
2. Mit Freigabe durch Otto je Deploy (Required Reviewer; „Prevent self-review“ aus)
3. Nur von Hand (`workflow_dispatch`)

**F6 — Ab wann öffentlich, und was ist bis Teil 2 offen?**
1. Bis M6-12 fertig ist: Zugangssperre am Proxy (Basic Auth), Sitemap nicht angemeldet. Danach öffentlich lesen (Katalog, Suche, Kacheln, Seiten der Datensätze) mit Grenzen je IP; Processing und Jobs nur für Otto bis zu den Kontingenten **(Empfehlung)**
2. Sofort öffentlich lesen, Processing nur für Otto
3. Bis Teil 2 nie öffentlich (dann kein Nutzen aus M5-25)
4. Sofort alles öffentlich mit Grenzen je IP

**F7 — Domain?**
1. Otto wählt Namen und Registrar; Anbieter in der EU mit DNSSEC; Subdomain-frei (ein Ursprung, Pfade wie im Entwicklungsserver) **(Empfehlung)**
2. Domain beim Hoster
3. Eine Subdomain einer bestehenden Domain Ottos

**F8 — Secrets?**
1. Dateien außerhalb des Checkouts (0600) über Compose `secrets:`; Notfallpaket im Passwortmanager plus Offline-Kopie; Deploy-Schlüssel nur in der Umgebung `production`; jährliche Rotation **(Empfehlung)**
2. `.env` mit allen Werten auf dem Server
3. sops + age im Repo (widerspricht `CLAUDE.md`)
4. Verwalteter Secret-Dienst (Infisical, Doppler, 1Password) oder OpenBao

**F9 — Backups?**
1. Teil 1: nächtlicher verschlüsselter Dump zu einem anderen Anbieter mit Object Lock (30 Tage); kein Backup der S3-Nutzdaten; Restore-Test monatlich. Teil 2: dazu pgBackRest mit WAL **(Empfehlung)**
2. Gleich pgBackRest mit WAL
3. Wie 1, dazu Kopie der Übersichten und Anzeige-Dateien (spart Anfragen an Quellen nach einem Verlust beim S3)

**F10 — Überwachung und Log-Fristen?**
1. Externer Dienst (HTTP, Zertifikat, Herzschläge) und Beszel; Alarm per E-Mail und Push; Proxy-Log mit gekürzter IP, 7 Tage; übrige Logs 14 Tage **(Empfehlung)**
2. Uptime Kuma auf einer zweiten kleinen VM (~5 €) statt externem Dienst
3. Prometheus, Grafana, Alertmanager von Anfang an

**F11 — Ausgehende IP?**
1. Eine feste IPv4 und IPv6 für alles, Reverse-DNS, Infoseite `/about/crawler`, Kontakt über Funktionsadresse oder Formular, keine Rotation **(Empfehlung)**
2. Wie 1, dazu eine zweite IP nur für Harvest und Proben (Ruf getrennt, Grenzen weiter je Host gemeinsam)
3. Ohne Reverse-DNS und Infoseite (nur `User-Agent`)

**F12 — Git-Weg des Harvest vom Server (`adr/0025` §6.5: P2 oder P3 mit M6)?**
1. P2 mit einer eigenen GitHub-App nur für dieses Repo (Rechte `contents`, `pull_requests`), privater Schlüssel als Secret auf dem Server, kurzlebige Token; dazu ein Pflicht-Check, dass PRs der App nur Datenpfade ändern (`backend/catalog/approvals/`, `candidates/`, `source_candidates/`, `licenses/`, `docs/harvest/`), weil jeder Merge nach F5 deployt wird **(Empfehlung)**
2. P2 mit einem fein begrenzten Token von Ottos Konto mit Ablauf (merged als Otto)
3. P3: geplanter Workflow holt die Dateien vom Server und öffnet den PR (Workflow braucht SSH zum Server; Ereignisse des eingebauten Tokens starten die CI nicht)
4. P1 bleibt: Server bereitet vor, Otto öffnet den PR von seinem Rechner

**F13 — Takt des Harvest-Laufs und Ende des Doppelklicks?**
1. Täglich nachts; ein Lauf ohne Neues öffnet keinen PR (wie heute); Ottos Doppelklick läuft danach nur noch als lokaler Probelauf ohne Push und PR **(Empfehlung)**
2. Zweimal je Woche; Doppelklick wie 1
3. Wöchentlich; Doppelklick bleibt daneben für Läufe von Hand

**F14 — Erstbefüllung der Datenbank auf dem Server?**
1. Neu ernten auf dem Server (Vermerk `adr/0033` §14); die ersten Läufe dauern länger, Linkprüfung und Anzeige-Prüfung holen über mehrere Läufe auf **(Empfehlung)**
2. Dump von Ottos lokaler Datenbank einspielen (schneller, trägt aber lokalen Zustand mit)

**F15 — Modell der Vektorsuche je Instanz `api` (Otto, 27.11.: mit der Planung von M6)?**
1. Bleibt im Prozess `api` (~0,7 GB je Instanz); auf einem Server läuft eine Instanz; neu entscheiden mit einem zweiten Server **(Empfehlung)**
2. Eigener Dienst für Einbettungen, den `api` und `catalog-load` aufrufen

**F16 — Was wird aus den übrigen Inhalten von M6** (Processing Units, Quota-Ledger, Grenzen je Nutzer, Egress-Proxy, CDN, OpenTelemetry, Lasttest, öffentliche API-Doku, Python-Client, QGIS, Datacube, `paid_offer`) **und den Vermerken aus M5-35** (B6, W1–W4, Bündelung W6)?
1. Ein Teil 3 von M6 nach Teil 2, mit eigenem Plan; die Abnahme des Projektplans (Lasttest, externer Python-Client) gilt für Teil 3; B6, W1–W4 und W6 ruhen, bis ein zweiter Server oder eine zweite Instanz kommt **(Empfehlung)**
2. Alles in Teil 2
3. Nach M7 verschieben und die Abnahme von M6 auf Teil 1 und 2 begrenzen

**F17 — Objektspeicher in Produktion (`adr/0012` K7)?**
1. K7 bleibt: verwalteter S3 des Anbieters aus F1, sofern O3 bestanden ist (Rechte je Schlüssel, Lebenszyklus mit Präfix) **(Empfehlung)**
2. Garage auf dem Server wie lokal, mit Metadaten-Snapshots und Sicherung der Objekte (ändert K7)
3. Verwalteter S3 eines anderen Anbieters als der Server

---

## 12a. Antworten Otto (30.11.2026)

- **F1 = 2:** dedizierter Hetzner-Server statt Hetzner Cloud (Preise §4.1, §10; Nachteile §4.2).
- **F2 = 1,** mit der Präzisierung: R-H misst auf einer kleinen Hetzner-Cloud-VM im selben Rechenzentrum wie der geplante AX-Server (M6-01).
- **F3 abweichend:** dedizierter Hetzner-Server der AX-Klasse, 8 Kerne, 64 GB ECC, mindestens 1 TB NVMe im RAID 1, Standort Falkenstein oder Nürnberg. Grund: Seit der Preisrunde vom 15.06.2026 kostet CCX33 rund 138 € netto, ein AX42 mit 64 GB laut Suchtreffern rund 46–57 € [S, Quellen §10]. Preis vor der Bestellung auf hetzner.com prüfen.
- **F4–F16 = 1** (Empfehlungen wie in §12).
- **F5 = 1 mit Bedingung:** Den neuen Workflow unter `.github/workflows/` erlaubt Otto erst mit dem Auftrag der jeweiligen M6-Aufgabe (M6-07, ggf. der Pflicht-Check aus F12 in M6-10), nicht mit diesem Plan.
- **F17 = 1:** O3 gilt laut Hetzner-Doku als erfüllbar (Bucket-Policy mit freigegebenen Schlüsseln, `docs.hetzner.com/storage/object-storage/faq/s3-credentials`); Object Lock gibt es dort auch. M6-03 bestätigt den Lebenszyklus mit Präfix am Testkonto.

**Folgen [A]:** Für M6-01 und den Server gilt die Freigabe der Kosten erst mit der jeweiligen Bestellung durch Otto (Projektplan §1.1). Postgres läuft selbst im Compose (kein verwaltetes Postgres bei Hetzner). Die Antworten gehen mit M6-02 in den ADR „Betrieb auf einem Server“.

**Nachtrag M6-02 (30.11.2026):** Die Antworten stehen als Entscheidung in `adr/0042` (angenommen am 30.11.2026). **F3 ist neu entschieden** (Otto, 30.11.2026, 14:55): AX42-1 in FSN1, 64 GB ohne ECC, 2 × 512 GB NVMe im RAID 1; das ersetzt den Punkt F3 oben (Begründung und Ausgleich in §4.2). Die Fragen G1–G6 aus `adr/0042` §13 hat Otto am 30.11.2026 mit je 1 beantwortet (`adr/0042` §13a).

---

## 13. Folgen für andere Dokumente

Erst mit Ottos Antworten, in M6-02 bzw. der jeweiligen Aufgabe:

- `projektplan.md` §4 M6: Verweis auf diesen Plan; Stand von Teil 1 und 2.
- `architekturplan.md` 12.1 (Topologie in Produktion), 12.2 (Anbieter), 15.3 (Cloud-Anbieter, Identity-Provider entschieden).
- `projektuebersicht.md` §16 (Cloud-Provider).
- `adr/0012` (Anbieter des verwalteten S3), `adr/0022` §7.6 (Shortlist nach Messung), `adr/0025` §6.5 (P2/P3 entschieden), `adr/0033` §14 (Sicherung, Erstbefüllung).
- `docs/cloud-umgebung.md`: Vermerk W2 („`WORKER_WORKDIR` nie zwischen Workern teilen“), den `m5-27-abnahme.md` §15.4 verlangt und der dort noch fehlt.
- Backlog: pflegt Otto bzw. der Planungs-Chat (`docs/plans/README.md`).

---

## 14. Quellen

**Im Repo (P):** wie unter „Grundlage“ oben; dazu `docker-compose.yml`, `.env.example`, `backend/Dockerfile`, `frontend/vite.config.ts`, `frontend/src/api.ts` (`BASE`), `backend/earthx/gateway/client.py` (`_log`), `scripts/harvest-cycle.ps1`, `docs/plans/m4/m4-20-abnahme.md` §14, `docs/ENTSCHEIDUNGSLOG.md` (Zeilen vom 20.09.2026 zur Ratenbegrenzung, vom 28.–30.11.2026).

**P\* (GitHub-Seiten, über Hilfsagenten gelesen am 30.11.2026):**
- Watchtower archiviert: https://github.com/containrrr/watchtower, https://github.com/containrrr/watchtower/discussions/2135
- Kamal, kamal-proxy: https://github.com/basecamp/kamal, https://github.com/basecamp/kamal-proxy
- docker-rollout: https://github.com/Wowu/docker-rollout
- Attestierung: https://github.com/actions/attest-build-provenance
- Caddy, Traefik: https://github.com/caddyserver/caddy/releases, https://github.com/traefik/traefik/releases
- Beszel, Uptime Kuma, Gatus, Ofelia: https://github.com/henrygd/beszel, https://github.com/louislam/uptime-kuma/releases, https://github.com/TwiN/gatus, https://github.com/mcuadros/ofelia
- pgBackRest: https://github.com/pgbackrest/pgbackrest

**S (Suchtreffer, 30.11.2026; Seite selbst nicht gelesen):**
- Hetzner: https://docs.hetzner.com/general/infrastructure-and-availability/price-adjustment/, https://www.hetzner.com/pressroom/standardization-and-price-adjustment-of-our-server-products/, https://www.hetzner.com/pressroom/price-reduction-cloud-servers-in-helsinki-now-15-percent-cheaper/, https://aihostinglab.com/providers/hetzner/price-increase-2026/ (API-Prüfung 05.11.2026), https://cloudtally.eu/hetzner-cloud-prices, https://wz-it.com/blog/hetzner-preiserhoehung-juni-2026-cpx-ccx-alternativen/, https://www.hetzner.com/storage/object-storage/pricing/, https://www.hetzner.com/storage/storage-box/bx11/, https://www.hetzner.com/legal/cloud-server, https://docs.hetzner.com/general/company-and-policy/data-protection-at-hetzner
- Weitere Anbieter: https://www.netcup.com/en/server/root-server, https://lowendtalk.com/discussion/221336/netcup-price-increase-september-2026, https://docs.ovhcloud.com/en/guides/public-cloud/databases/postgresql-extensions, https://www.scaleway.com/en/pricing/managed-databases-pricing/, https://docs.ionos.com/cloud/support/general-information/price-list/ionos-cloud-eur-en, https://docs.stackit.cloud/products/databases/postgresql-flex/reference/supported-extensions/, https://pcr.cloud-mercato.com/providers/t-systems/flavors/s3.2xlarge.4, https://calculator.exoscale.com/database, https://www.exoscale.com/dpa/, https://upcloud.com/docs/products/managed-postgresql/pricing/, https://www.doit.com/compute/spot/eu-central-1/m7i.2xlarge, https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-extensions.html
- IP-Ruf: https://focsec.com/asn/AS24940, https://incolumitas.com/2022/03/09/find-out-if-an-IP-address-belongs-to-a-hosting-provider/
- Backup: https://www.postgresql.org/docs/17/app-pgdump.html, https://pgbackrest.org/news.html, https://www.postgresql.org/about/news/pgbackrest-2600-released-3416/, https://www.theregister.com/databases/2026/05/20/postgresql-backup-tool-gets-some-backup-of-its-own-after-sole-maintainer-sounds-alarm/5242822, https://github.com/wal-g/wal-g, https://docs.pgbarman.org/release/3.17.0/user_guide/barman_cloud.html, https://postgresql.org/message-id/729065.1744330102%40sss.pgh.pa.us
- Ziele: https://www.backblaze.com/cloud-storage/pricing, https://www.backblaze.com/docs/cloud-storage-object-lock, https://scaleway.com/en/pricing/storage, https://www.scaleway.com/en/docs/object-storage/how-to/use-object-lock/, https://www.ovhcloud.com/en/public-cloud/cold-archive/, https://aws.amazon.com/glacier/, https://docs.wasabi.com/docs/may-2026-wasabi-pricing
- Garage: https://garagehq.deuxfleurs.fr/documentation/reference-manual/known-issues/, https://garagehq.deuxfleurs.fr/documentation/reference-manual/configuration/, https://garagehq.deuxfleurs.fr/documentation/reference-manual/s3-compatibility/
- Secrets: https://docs.docker.com/compose/how-tos/use-secrets/, https://man7.org/linux/man-pages/man1/systemd-creds.1.html, https://fluxcd.io/docs/guides/mozilla-sops/, https://openbao.org
- GitHub: https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments, https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target, https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations
- TLS, CDN: https://letsencrypt.org/2025/12/02/from-90-to-45, https://letsencrypt.org/2024/12/05/ending-ocsp, https://letsencrypt.org/docs/rate-limits/, https://www.cloudflare.com/data-localization, https://www.wilmerhale.com/en/insights/blogs/wilmerhale-privacy-and-cybersecurity-law/20251201-european-court-of-justice-to-review-challenge-to-eu-us-data-privacy-framework
- Überwachung, Logs: https://healthchecks.io/pricing, https://betterstack.com/uptime/pricing, https://grafana.com/docs/loki/latest/send-data/promtail/, https://www.e-recht24.de/datenschutz/10387-datenschutz-speicherung-ip-adresse.html, https://datenschutzkonferenz-online.de/media/oh/20221130_OH_Telemedien_2021_Version_1_1.pdf
- Ausgehend: https://datatracker.ietf.org/doc/html/rfc9309, https://www.ietf.org/archive/id/draft-illyes-aipref-cbcp-04.html, https://operations.osmfoundation.org/policies/nominatim/, https://documentation.dataspace.copernicus.eu/Quotas.html, https://aws.amazon.com/premiumsupport/knowledge-center/http-5xx-errors-s3/, https://www.geo.admin.ch/en/change-limits-fair-use, https://repost.aws/questions/QUiV9MZxnrRPuqu5hNPtRW_A/github-com-not-reachable-from-an-ipv6-only-ec2-instance
