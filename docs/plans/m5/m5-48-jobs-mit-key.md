# M5-48 — Jobs mit Key (Processing und Download von Daten mit eigenem Key, zuerst Sentinel-1 GRD von CDSE): Plan

**Stand:** 25.12.2026, **Fassung 2: J1–J15 = 1 mit Auflagen zu J1 (Otto, 23.12.2026, §9a); Fassung 1 war der Plan mit den Fragen.** Draft-PR [#614](https://github.com/oscipal/earthX/pull/614). Bau-PR 1 [#618](https://github.com/oscipal/earthX/pull/618) (§9b), Bau-PR 2 [#620](https://github.com/oscipal/earthX/pull/620) mit der Gesamtprobe (§9c).
**Aufgabe:** M5-48 aus `adr/0034` §10 (Zeile M5-48); Auftrag Otto 23.12.2026, **Stufe B**, höchstens zwei Bau-PRs, der
zweite auf einem zweiten `claude/`-Branch. Dieser Plan-PR zählt nicht. Gebaut wird erst nach Ottos Antworten.

**Grundlage (Rang beachten):** `adr/0034` §5.4 mit dem Nachtrag Otto vom 19.12.2026 (Hülle `jobs` liest den Key des
Eigentümers aus `identity.user_key`, öffnet ihn mit S29, gibt die Werte über die Pipe ans Kind; keine Freigabe je Lauf;
der Key nie in der Auftragskopie), §5.5, §6.3 mit den Nachträgen bis 21.12.2026, §6.4, §7.1 (C1a), §7.2, §7.3, §9 (T2,
T7, T8, T13), §10 (Zeile M5-48), §13 (F3, F6); `docs/plans/m5/m5-47-kacheln-mit-key.md` §3.4, §3.7, §3.8, §3.11, §9a
(H5, H6, H13, H22–H24, H30, H31); `docs/plans/m5/m5-46-gateway-nachweis.md` §3.3, §4.2; `docs/plans/m5/m5-45-keys-am-konto.md`
(S29); `docs/plans/m6/m6-35-lokale-gesamtprobe.md` §2.3, §3 (PR 2); `docs/plans/m6/m6-28-key-arten-clms-aws.md` §7;
`KLAERUNGEN` B8 (mit den Nachträgen M5-44 und M5-46), B9, B11; `architekturplan.md` 3.1, 6.4 (mit Nachtrag NM4-33), 7.3,
11; `docs/ui/leitfaden.md` §2 (Zeilen „Unlock“, „Update key“), §8a; `docs/lokale-pruefung.md`.

**Grenzen:** Modulgrenzen nach `architekturplan.md` 3.1; **keine Importregel ändert sich ohne Ottos Freigabe** (J2). Der
Worker-Kern (`processing`) bleibt zustandslos und ohne Plattformdienste (B9). Ausgehend nur über `gateway`, Nachweis nur
an Key-Hosts aus `hosts.yaml`. Keine Secrets, Keys, Hostnamen außer den öffentlichen der Registry, Konto-IDs, Item-IDs
oder AOIs im Repo oder PR. Keine Anfrage an eine reale Quelle aus der Sitzung. Nichts unter `.github/` ohne Ottos
Erlaubnis (§5.4: nicht nötig). Oberflächentexte nur Englisch.

**Belegstufen:** **P** im Repo gelesen (Stand `main` 3ab3412), **S** Vorwissen, Wortlaut nicht geprüft, **A** eigene
Ableitung. Gemessen wurde in dieser Sitzung nichts.

---

## 0. Kurzfassung

1. **Wer öffnet den Key (§2.1, J1):** Empfehlung: **nicht der Worker.** `api` hält S29 schon allein und öffnet den Key
   eines Laufs auf Anfrage der Hülle `jobs` über einen **Unix-Socket**, den nur `api` und `worker` teilen. Die Hülle
   zeigt dafür ein **Einmal-Ticket**, das sie beim Abholen des Laufs in die Zeile des Laufs schreibt; `api` löscht es
   beim Öffnen. So bleibt S29 in einem Dienst (T13 nicht doppelt, wie M5-47 H6), der Worker bekommt weder S29 noch
   Zugang zum Schema `identity`, und ein Einbruch in den Worker reicht nur an die Keys von Konten mit wartenden
   Key-Läufen, nicht an alle.
2. **Importkante (§2.2, J2):** Mit J1 = 1 braucht `jobs` **kein** `identity`; der Vertrag `jobs` bleibt, wie er ist. Neu
   ist eine eng begrenzte Ausnahme von „nur über gateway“ für den Socket `jobs → api` (Nachtrag B8, nur Otto). Nur mit
   J1 = 3 (S29 im Worker) wäre die Kante `jobs → identity` nötig, dann nur zu zwei Dateien.
3. **Kern bleibt zustandslos (§2.3):** Das Kind bekommt die Werte als erste Nachricht über die Pipe, baut daraus den
   `Credential` und gibt ihn dem Kern als Argument; nichts davon in `recipe.json`, Arbeitsverzeichnis, Argumenten des
   Prozesses, Umgebung oder Log.
4. **Prüfung vor dem Job (§2.5, J3):** `api` prüft den Key bei der Annahme (Regeln H22/H23, Sperre G5). Bestätigt →
   Annahme; unbestätigt → `409` mit „Key stored. Not confirmed by <Anbieter> yet.“; abgelehnt → `409` mit Schloss;
   nicht erreichbar → `503`; Ablauf vor dem geschätzten Ende → `409`.
5. **Während des Laufs (§2.6, J4, J5):** „Remove key“ bricht die wartenden und laufenden Key-Läufe des Kontos bei diesem
   Anbieter ab. Eine Ablehnung wird wie an der Kachel einmal über eine neue Verbindung wiederholt; danach endet der Lauf
   mit eigener Fehlerart, und die Hülle meldet sie `api`, das die Prüfung nach H23 anstößt. Der Worker löscht und sperrt
   nie einen Key („502 statt Sperre“).
6. **Grenze je Key (§2.8, J6):** feste Teilung der 4 Verbindungen: Kacheln 2, Jobs 2; höchstens ein Key-Lauf je Konto
   und Anbieter zugleich; das Kind zählt mit `KeyLimits` auf 2.
7. **Lauf und Cache (§2.9, J10):** Key-Läufe verschiedener Konten teilen nie einen Lauf und nie einen Cache-Treffer;
   Kennzeichen des Laufs als Spalte, nicht im Rezept.
8. **Ergebnisse privat (§2.10, J7):** `results_shareable: false` für CDSE bis zur Antwort des Anwalts (R28); Ergebnisse
   aus Key-Daten sieht und lädt nur das Konto des Eigentümers, Kacheln über `api` mit Prüfung des Eigentümers; „Share“
   gesperrt.
9. **Download (§2.11, J8):** „Download crop“ und der Download einer Ebene als **Export-Job** im Worker (wie bei allen
   anderen über der Grenze des synchronen Zuschnitts); „Download full scene“ bleibt beim Anbieter (Link), weil kein Byte
   der Originale durch das Backend läuft (`architekturplan.md` 6.4, NM4-33) und der Browser ohne Key nicht bei CDSE liest.
10. **Logs (§2.13):** kein Key, kein href, keine signierte URL; Fangwert durch Job, Abbruch, Ablehnung und Löschen des
    Kontos.
11. **Konto löschen (§2.14):** D9 nimmt Key-Läufe mit; Zählung `0` im Endblock.
12. **Gesamtprobe (§3, J12):** Overlay `keys` um `worker` und einen zweiten Silo als Objektspeicher der Probe erweitert;
    echte Jobs auf der synthetischen Szene aus M5-47, ohne echten Key. **Ersetzt M6-35 PR 2** (Job-Stand-ins).
13. **Schnitt (§5, J14):** PR 1 der Weg des Keys bis zum fertigen Ergebnis (Backend); PR 2 Ergebnisse privat, Download,
    Oberfläche, Gesamtprobe.

---

## 1. Befund am Code [P]

| Thema | heute | Folge für M5-48 |
|---|---|---|
| Annahme (`api/intake.py`, `_prepare`) | `registry.key_provider(config)` gesetzt → `409` „processing … with your own key comes later“ | ersetzt durch die Prüfung §2.5 |
| `/keyed/` (`api/keyed_tiles.py`) | ein `op` an einer Kachel → `409` (H13) | J9 |
| Oberfläche (`frontend/src/keyedAccess.ts`) | `KEYED_LATER` „Not available yet for data that needs your own key“ an „Download crop“, „Download full scene“, Download einer Ebene, „Process“ (`ViewBar.tsx`, `LayerDownload.tsx`, `ProcessingPanel.tsx`) | §2.15 |
| Hülle (`jobs/worker.py`) | `_run_one` schreibt `recipe.json`, startet das Kind per `spawn` mit Pipe; loggt Lauf, Versuch, Ausgang, Fehlerklasse, Hosts | Abholen des Keys vor dem Start (§2.1) |
| Kind (`jobs/child.py`) | liest `recipe.json`, `configure_logging()`, Nachrichten `progress`, `pace`/`account`, `done`, `failed` | erste Nachricht `key` (§2.3) |
| Abholen (`jobs/queue.py`, `CLAIM_SQL`) | Grenzen global, je Host, je Konto (`earthx_account_limits.running`); `Claim` ohne Eigentümer | Ticket, Anbieter, Regel „ein Key-Lauf je Konto und Anbieter“ (§2.1, §2.8) |
| Lauf und Job (`jobs/submit.py`) | gleiche Aufträge teilen einen Lauf (`run_key`), Cache über `cache_key`; Export mit eigenem Schlüssel `run_key:recipe_id`; `earthx_run.owner` nur bei `counted` | §2.9 |
| Fehlerarten (`jobs/queue.py`) | `RETRYABLE` = `source_timeout`, `source_5xx`, `lease_lost`; `readers/keyed.py::failure_kind` kennt `credential_rejected` | neue Arten §2.7 |
| `Credential` (`readers/credential.py`) | nicht picklebar, Filter `in_use` am Log; `jobs` darf `readers` nicht importieren | Bau im Kind über `processing` (§2.3) |
| `KeyedVia` (`readers/keyed.py`) | Gateway, Loop, Kopfcache, `KeyLimits`, Blockcache je Prozess; gebaut in `api` | Bau im Kind über `readers` (§2.3) |
| Grenze je Key (`readers/key_limits.py`) | `floor(connections_per_key / EARTHX_KEYED_INSTANCES)` je Prozess, heute nur `api` (4) | §2.8 |
| Secrets (`compose.prod.yaml`) | S29 (`identity-user-keys`) und `identity-pgpass` nur in `api`; `worker` hat Datenbank (Rolle der Jobs) und Objektspeicher, kein `identity` | §2.1 |
| Importregeln (`.importlinter`) | `jobs` darf `gateway`, `catalog`, `readers`, `access`, `identity` nicht; `architekturplan.md` 3.1 nennt `identity` „nur für die Freigaben je Lauf (F3, mit M5-48)“ | §2.2 |
| Ergebnisse | Jobs nur für ihr Konto (`processing_route._own`, K8); Kacheln eines Ergebnisses im `tiler` unter `/results/{result_id}` ohne Datenbank, die ID ist der Zugang; Download-Links nach ID; Permalinks und Bündel | §2.10 |
| `providers.yaml` | `cdse.results_shareable: true` (H5, „bis zur Rechtsklärung“) | J7 |
| Konto löschen (`jobs/owners.py::forget`) | bricht Laufendes ab, löscht Jobs mit Frist, Permalinks, Bündel | §2.14 |
| Probe (`deploy/probe/compose.keys.yaml`) | `api`, Silo als S3-Fixture, synthetische Szene `probe-keyed`; kein `worker`, kein `tiler`, kein Objektspeicher | §3 |
| M6-35 PR 2 | Job-Stand-ins in der Datenbank der Probe, nicht gebaut | ersetzt (§3, J12) |

---

## 2. Entwurf

### 2.1 Wer öffnet den Key (J1)

Der Nachtrag vom 19.12.2026 lässt offen, ob der Worker-Container S29 halten darf (T2, T13). Was der Worker heute
hält: Datenbank (Rolle der Jobs) und den Schlüssel des Objektspeichers für Ergebnisse. Das Kind parst fremde Rasterdateien
mit GDAL im selben Container und unter demselben Nutzer wie die Hülle [P, `jobs/worker.py`]; ein Einbruch über eine
präparierte Datei (T2) liest, was der Container liest [A].

| | S29 bei | Zugang zu `identity` | Einbruch in den Worker reicht an | Importkante | neue Ausnahme |
|---|---|---|---|---|---|
| **1** `api` öffnet über Unix-Socket (**Empfehlung**) | `api` allein | nur `api` | Keys der Konten, deren Key-Läufe die Rolle der Jobs abholen kann (wartend) | keine | Socket `jobs → api` (B8) |
| 2 eigener kleiner Dienst `key-opener` | `api` und `key-opener` | `key-opener` mit enger Rolle | wie 1 | keine | wie 1, dazu ein Dienst |
| 3 Worker hält S29 (Nachtrag wörtlich) | `api` und `worker` | `worker` (Lesen von `identity.user_key`) | **alle** Keys | `jobs → identity` | keine |
| 4 keine Cloud-Jobs mit Key | `api` | `api` | nichts | keine | keine; nur Runner (W4) |

**Ablauf bei J1 = 1:**

1. `api` nimmt den Auftrag an (§2.5) und legt den Lauf mit `key_provider = cdse` und `owner` an (§2.9).
2. `queue.claim` schreibt für einen Key-Lauf zwei zufällige **Tickets** (je 128 Bit) als SHA-256 in die Zeile: eines
   zum Öffnen (`key_ticket_sha`), eines zum Melden einer Ablehnung (`report_ticket_sha`, §2.6), und gibt sie nur an die
   Hülle zurück. Ein neuer Versuch schreibt neue. **Bindung (Auflage Otto, §9a):** Jedes Ticket ist an Lauf, Versuch und
   Eigentümer gebunden (der Hash nimmt Lauf, Versuch und Eigentümer mit auf, die Zeile hält sie fest) und gilt einmal.
   Das Ticket zum Öffnen gilt **30 s** ab dem Abholen (`key_ticket_until`); die Hülle schickt es vor dem Start des Kinds,
   gewöhnlich binnen einer Sekunde [A]. Das Ticket zum Melden gilt, solange dieser Versuch den Lauf hält (Lease), und
   öffnet keinen Key.
3. Die Hülle schickt vor dem Start des Kinds eine Zeile JSON an den Socket von `api`: `{"ticket": …}`.
4. `api` löscht das Ticket in einer Anweisung (`UPDATE … SET key_ticket_sha = NULL WHERE key_ticket_sha = $1 AND
   status = 'running' AND attempt = <gebundener Versuch> AND owner = <gebundener Eigentümer> AND lease_until > now() AND
   key_ticket_until > now() RETURNING owner, key_provider`). Ist der Lauf nicht vom Worker abgeholt und laufend, ist das
   Ticket falsch, verbraucht, fremd (anderer Lauf, Versuch oder Eigentümer) oder abgelaufen, antwortet `api` mit
   `{"refused": "credential_missing"}`, für alle Fälle gleich. Sonst öffnet `api` den Key des Eigentümers mit S29 (dieselben Zustände wie
   `/keyed/`: `USABLE`) und antwortet mit den beiden Werten oder mit `{"refused": "credential_missing"}`. Ein Ticket
   öffnet genau einmal, auch über mehrere `api`-Prozesse; `api` hält keinen Zustand dafür.
5. Die Hülle gibt die Werte sofort über die Pipe ans Kind (§2.3) und vergisst sie; sie stehen nie in einem Objekt, das
   geloggt, gepickelt in eine Datei oder in die Datenbank geschrieben wird.

- **Socket:** ein eigenes Volume nur für `api` und `worker` (etwa `/run/earthx/keys/open.sock`), Rechte nur für deren
  Nutzer (Ordner 0770, Socket 0660, Gruppe der beiden), **kein Port im Netz**; eine Zeile je Verbindung, Antwort höchstens
  1 KiB, Frist 5 s. Geprüft statisch in `backend/tests/compose/test_compose_prod.py` und `test_compose_worker.py` (Volume
  nur an diesen zwei Diensten, kein Port) und im Job `compose-topology` über die Healthchecks von `api` (Socket gebunden,
  Rechte) und `worker` (Socket erreichbar), ohne Änderung an `.github/` (§9a). `api` nimmt höchstens 4 Verbindungen zugleich an und je Sekunde 20;
  danach schließt es ohne Antwort. Kein HTTP, kein TCP, kein Port.
- **`api` nicht da** (Neustart beim Ausrollen): Der Versuch endet als `key_unreachable` (wiederholbar, §2.7) und geht mit
  dem Rückstand der Queue erneut; ein Kind startet nie ohne Key.
- **Mehrere `api`-Prozesse auf einem Rechner:** je Prozess ein eigener Name im Volume; die Hülle nimmt den ersten, der
  antwortet. Über mehrere Rechner trägt ein Unix-Socket nicht; dann TCP im internen Netz mit eigener Prüfung (nicht in
  M5-48, Prinzip 16 bleibt mit einem Rechner erfüllt).
- **Was die Rolle der Jobs dafür darf:** das Ticket schreiben, nichts in `identity`. Ob sie Läufe anlegen kann
  (`INSERT` auf `earthx_run`), prüft PR 1; wenn ja, wird das Recht entzogen, damit ein Einbruch keinen Key-Lauf eines
  fremden Kontos erfinden kann (sonst wäre Option 1 so weit wie 3).
- **Audit (J15):** Jedes Öffnen schreibt `key_used` mit Anbieter und Zeit an das Konto, ohne Lauf, Fläche oder Datensatz.

### 2.2 Importkante `jobs → identity` (J2)

- **Mit J1 = 1 oder 2:** keine Kante. Die Hülle spricht den Socket mit der Standardbibliothek (`jobs/key_socket.py`),
  die Gegenseite liegt in `api` (`api/key_socket.py`, importiert `identity` und `jobs`, beides erlaubt). Der Vertrag
  `jobs` bleibt unverändert. Neu ist ein Test, dass in `jobs` nur `key_socket.py` einen Socket öffnet, nur `AF_UNIX`, nur
  zum Pfad aus der Konfiguration, und in `api` nur `key_socket.py` einen solchen Socket bindet.
- **Regeltexte (nur Otto):** `KLAERUNGEN` B8 bekommt einen Nachtrag „`jobs` zu `api` nur über den Unix-Socket zum
  Öffnen des Keys eines Laufs, kein anderes Ziel“; `architekturplan.md` 3.1 Zeile `jobs`: „`identity` nur für die
  Freigaben je Lauf“ wird gestrichen und durch „Socket zu `api` nur zum Öffnen des Keys eines Laufs“ ersetzt.
- **Mit J1 = 3:** Kante `jobs → identity` nur zu `earthx.identity.user_keys` und einer neuen Datei
  `earthx.identity.run_keys` (Lesen einer Zeile), durchgesetzt wie beim `runner` mit der Liste der übrigen Dateien von
  `identity` als verboten; dazu S29 und eine eigene Datenbankrolle mit `SELECT` auf `identity.user_key` im Worker.

### 2.3 Das Kind und der Kern (B9)

- Für einen Key-Lauf schickt die Hülle als **erste** Nachricht `("key", {"access_key_id": …, "secret_access_key": …})`,
  nach dem Start und vor allem anderen; ein Lauf ohne Key bekommt keine. Kommt sie nicht binnen 10 s, endet das Kind mit
  `credential_missing`. Nie in `args` des Prozesses, in der Umgebung, im Arbeitsverzeichnis oder in `recipe.json`.
- Das Kind baut daraus den `Credential` über `processing` (neu: `processing.keyed.credential_for(provider, values)`,
  reicht an `readers` durch) und einen `KeyedVia` des Kinds über `readers` (neu: `readers.keyed.child_via(hosts,
  share)`: eigenes Gateway mit der Allowlist aus den Hosts des Rezepts, Loop in einem Faden, Kopfcache, `KeyLimits` mit
  dem Anteil aus §2.8, **kein Blockcache**, weil ein Lauf jeden Block einmal liest [A]).
- Der Kern bekommt `credential` als Argument von `run(…)`, gibt ihn an `access.open_asset_ref` weiter und hält nichts
  zwischen Aufrufen. Ein Lauf ohne Key bekommt `None`; ein Key-Datensatz ohne `credential` scheitert vor dem ersten
  Lesen (Test).
- Das Kind schaltet `credential.in_use` ein, `CPL_DEBUG` und `CPL_CURL_VERBOSE` bleiben aus; Kern-Dumps aus
  (`RLIMIT_CORE` 0), damit ein Absturz keinen Speicher mit dem Key auf die Platte schreibt [A].
- Am Ende jedes Ausgangs endet das Kind; die Werte leben nur in seinem Speicher. Ein zweiter Versuch holt den Key neu
  (neues Ticket).

### 2.4 Nur über `gateway`, nur an Key-Hosts

- Der Nachweis geht nur an Hosts mit `credential: cdse` in `hosts.yaml` (M5-46); jeder andere Host des Rezepts wird
  ohne Signatur gelesen oder abgelehnt, wie in `api`. Die Allowlist des Kinds bleibt die aus dem Rezept (B9).
- Die Plätze je Host (M6-26) gelten wie heute über `("pace", host)`; die Grenze je Key kommt dazu (§2.8).
- Signatur V4 nur am ersten Hop, nie Weiterleitung, nie vorsignierte URL (`adr/0034` §5.4, §5.5).

### 2.5 Prüfung vor dem Job (J3)

`api` prüft bei der Annahme, synchron, mit dem Weg von `Keys.recheck` (H22: bis zu 5 Versuche über neue Verbindungen;
G5: ein Ergebnis jünger als 10 min gilt ohne neue Anfrage):

| Ergebnis | Antwort der Annahme |
|---|---|
| bestätigt (`206`) | angenommen |
| unbestätigt bzw. nur `InvalidAccessKeyId` | `409` „Key stored. Not confirmed by <Anbieter> yet.“ |
| abgelehnt (`SignatureDoesNotMatch`, H23 zählt) | `409` mit `X-EarthX-Locked`; gelöscht nur nach H23 |
| kein Key | `409` mit `X-EarthX-Locked` |
| nicht erreichbar | `503` „The key can't be checked at <Anbieter> right now. Try again later.“ |
| `expires_on` vor dem Ende der Frist des Laufs (`max_seconds` und Wartezeit, höchstens 24 h) | `409` „Key for <Anbieter> expires before the job could end.“ |

- Die Kostenschätzung (`POST …/estimate`) prüft nicht, sie sagt nur, was der Lauf bei CDSE liest
  („Reads about 3.2 GB at <Anbieter> with your key“, `adr/0034` §7.3). Kein zweiter Prüfweg im Worker: Der erste
  Bereich des Kinds ist ohnehin eine Prüfung.

### 2.6 Key entfernt oder abgelehnt während des Laufs (J4, J5)

- **Entfernt („Remove key“, J4 = 1):** `DELETE /keys/{provider}` bricht nach dem Löschen alle wartenden und laufenden
  Key-Läufe des Kontos bei diesem Anbieter ab (über `jobs.submit`, wie `owners.forget`). Ein laufendes Kind endet
  zwischen zwei Blöcken, spätestens nach `cancel_grace_seconds`. Fehlerart `credential_removed`. Ein Lauf, der danach
  noch startet, bekommt kein Ticket-Öffnen und endet mit `credential_missing`. „Update key“ (`PUT`) bricht nichts ab:
  der Lauf liest mit dem Key, den er hat.
- **Abgelehnt (J5 = 1):** wie an der Kachel (H24): eine `403` mit Key-Code wird einmal über eine neue Verbindung
  wiederholt.
  - Bleibt `SignatureDoesNotMatch`: Lauf endet mit `credential_rejected`, ohne zweiten Versuch.
  - Bleibt `InvalidAccessKeyId` (frischer Key hinter dem Load Balancer, `adr/0034` §6.3): `credential_unknown`,
    **wiederholbar** mit dem Rückstand der Queue (ein zweiter Versuch, H22 „derzeit nicht nutzbar“).
  - Die Hülle meldet den Code über denselben Socket (`{"report": <zweites Ticket>, "code": "<Code>"}`, §2.1); `api`
    löscht das Ticket und stößt `Keys.recheck` für Eigentümer und Anbieter des Laufs an. Löschen nur nach H23, das Audit `key_rejected`
    schreibt den Code. Der Worker löscht und sperrt nie selbst („502 statt Sperre“).
  - Teildateien werden verworfen wie bei jedem Fehler.
- **`429`** ist kein Key-Fehler: Warten wie heute. Ist das Monatskontingent erschöpft, stuft CDSE herab und sperrt nicht
  (`adr/0034` §6.1); es gibt kein eigenes Signal. Die Fehlerart `quota_exhausted` aus `adr/0034` §6.4 bekommt damit bei
  CDSE keinen Anlass und wird nicht gebaut; sie kommt mit dem ersten Anbieter, der ein Kontingent mit eigener Antwort
  meldet [A].

### 2.7 Fehlerarten

| Art | wann | wiederholbar | Text am Job (Englisch, J13) |
|---|---|---|---|
| `credential_missing` | kein Key beim Start | nein | „No key for <Anbieter> when the job started. Add one in the Data catalogue and run again.“ |
| `credential_removed` | Key während des Laufs entfernt | nein | „Stopped: the key for <Anbieter> was removed.“ |
| `credential_rejected` | `SignatureDoesNotMatch` nach Wiederholung | nein | „<Anbieter> rejected the key during the job. Update it in the Data catalogue and run again.“ |
| `credential_unknown` | `InvalidAccessKeyId` nach Wiederholung | ja (einmal) | „<Anbieter> doesn't accept this key right now. Try again later.“ |
| `key_unreachable` | Socket von `api` antwortet nicht | ja | „The job could not start. Try again later.“ |

Nur der Name der Art geht über die Pipe und in die Datenbank, nie ein Text der Quelle.

### 2.8 Grenze je Key auch im Worker (J6)

- `connections_per_key` (CDSE 4, H31) für alle Prozesse zusammen. Empfehlung **feste Teilung**: Kacheln 2 (`api`,
  `floor(2 / EARTHX_KEYED_INSTANCES)`), Jobs 2. Neue Spalte in `providers.yaml`: `job_connections_per_key: 2`, Startcheck
  `job_connections_per_key < connections_per_key`.
- **Höchstens ein Key-Lauf je Konto und Anbieter zugleich**, als Bedingung in `CLAIM_SQL` (cluster-weit, unter dem
  Advisory Lock des Abholens). Das Kind bekommt dann den ganzen Anteil der Jobs (2) für seine `KeyLimits`; die Summe
  bleibt ≤ 4.
- Preis [A]: Kacheln mit Key haben 2 statt 4 Verbindungen, auch wenn kein Job läuft. Option 2 (Zähler in Postgres)
  vermeidet das um eine Datenbankrunde je Bereich.

### 2.9 Lauf, Cache, Kennzeichen (J10)

- **Kein geteilter Lauf über Konten:** für einen Key-Lauf ist der Schlüssel `run_key:owner` (wie der Export mit
  `run_key:recipe_id`). Zwei Konten mit demselben Rezept lesen je mit ihrem Key (T7, C1a).
- **Cache-Treffer nur im selben Konto** (C1a: alles Dauerhafte je Nutzer): `cache_key:owner`; nie aus dem Lauf eines
  anderen Kontos. Ein Treffer liest nichts bei CDSE und braucht keinen Key.
- **Kennzeichen:** Spalte `earthx_run.key_provider` (Migration), gesetzt von `api` aus der Registry; `owner` ist bei
  einem Key-Lauf Pflicht (auch für Operatoren, `counted` bleibt davon getrennt). **Nicht im Rezept**: `adr/0034` §5.5
  schlug `requires_key` im Rezept vor; ein neues Feld änderte Fassung und Hash aller Rezepte (`adr/0020`), die Registry
  sagt dasselbe. Provenienz: `access: user_key`, `provider: cdse`, nie eine Kennung des Keys.

### 2.10 Ergebnisse aus Daten mit Key: privat (J7)

Vorgabe Otto (Auftrag 23.12.2026): bis zur Antwort des Anwalts (R28 in `docs/plans/m6/m6-12-oeffentlicher-betrieb.md`
§5, `docs/go-live.md` V12) privat, standardmäßig nicht teilbar. Das ändert H5 (`results_shareable: true`).

- `providers.yaml`: `cdse.results_shareable: false`. Bedeutung von `false` neu: **nur das Konto des Eigentümers**,
  nicht „jedes Konto mit gültigem Key desselben Anbieters“ (`adr/0034` §7.2). Nachtrag dort.
- **Kacheln eines solchen Ergebnisses** nicht im `tiler` (der kennt kein Konto): Die Hülle schreibt beim Hochladen
  `keyed: cdse` in die Metadaten des Objekts (`FILES_META`); der `tiler` antwortet für ein solches Ergebnis `403` mit
  `X-EarthX-Locked` und `no-store`, vor jedem Lesen. `api` liefert sie unter `/keyed/results/{result_id}/…` mit Sitzung
  und Prüfung des Eigentümers, `private, no-store` (dieselbe Fabrik wie `api/result_tiles.py`).
- **Download:** Links nur mit Sitzung des Eigentümers; „Links nach ID für jeden“ gilt dafür nicht. `ATTRIBUTION.txt`
  wie bei Sentinel („Contains modified Copernicus Sentinel data [Jahr]“).
- **Teilen:** Permalink und Bündel nehmen kein solches Ergebnis an (`409`); „Share“ gesperrt mit Tooltip (§2.15). Ein
  Permalink mit dem Auftrag (ohne Ergebnis) bleibt möglich: der Empfänger braucht dann seinen eigenen Key.
- Wechselt `results_shareable` später auf `true`, gilt das ohne Umbau für neue und alte Ergebnisse (Metadaten nennen nur
  den Anbieter).

### 2.11 Download mit Key (J8)

| Knopf | heute (ohne Key-Daten) | mit Key (Empfehlung) |
|---|---|---|
| „Download crop“ / „Download merged crop“ | synchron im `tiler`, über der Grenze Export-Job (M4-11a) | **immer Export-Job** im Worker (§2.1–§2.9); kein synchroner Zuschnitt in `api` (ein Zuschnitt braucht bis zu mehrere GB im Prozess [P, `api/tiler.py`], `api` hat 4 GB) |
| Download einer Ebene | wie „Download crop“ | wie „Download crop“; Ebene eines fertigen Key-Ergebnisses nur für den Eigentümer (§2.10) |
| „Download full scene(s)“ | Browser holt die Originale selbst von der Quelle (NM4-33) | **Link zur Quelle** („Download at the provider“), weil der Browser ohne Key nicht bei CDSE lesen kann und kein Byte der Originale durch das Backend läuft |

### 2.12 Vorschau mit Operator unter `/keyed/` (J9)

`architekturplan.md` 7.3: Vorschau und Ergebnis mit derselben Implementierung. Heute antwortet ein `op` an einer Kachel
unter `/keyed/` `409` (H13). Empfehlung: mit M5-48 frei, mit denselben Schritten wie jede Kachel unter `/keyed/`
(Prüfung vor jedem Cache, Budget, `private, no-store`).

### 2.13 Logs und Fangwerte

- **Nie im Log, in Fehlern, Antworten, Datenbank, Dateien:** Key, Teile davon, href, Bereich, signierte URL, Ticket.
  Die Hülle loggt wie heute Lauf, Versuch, Ausgang, Fehlerklasse und Host; die Nachricht `key` und die Antwort des
  Sockets nie, auch nicht ihre Länge. Fehler am Socket nur mit Klassennamen.
- **Fangwert-Test** (`backend/tests/canaries.py`, zwei Fangwert-Keys): Annahme, Lauf, Export, Abbruch, Ablehnung mitten
  im Lesen, „Remove key“ mitten im Lauf, Löschen des Kontos; danach kein Fangwert in Logs von `api`, Hülle und Kind,
  Arbeitsverzeichnis, `recipe.json`, `provenance.json`, Tabellen der Queue, Objekt-Metadaten, Ergebnisdateien. Die
  Signaturen am Fixture-Server gehören je dem Konto des Laufs.

### 2.14 Konto löschen (D9)

- `owners.forget` nimmt Key-Läufe mit (wartend: weg; laufend: Abbruch wie §2.6). Das Löschen der Keys bleibt Schritt
  von `identity`; ein Kind hält den Key höchstens bis zu seinem Ende (`cancel_grace_seconds`).
- Endblock der Gesamtprobe: `0` Jobs, `0` Läufe mit `owner` des gelöschten Kontos, `0` Zeilen in `identity.user_key`
  (§3, ersetzt M6-35 §2.3).

### 2.15 Oberfläche (Texte nach `docs/ui/leitfaden.md`, J13)

- `KEYED_LATER` entfällt. „Process“, „Download crop“ und der Download einer Ebene folgen dem Key wie „Crop to AOI“
  (`keyViewLock`): ohne Key „Needs a key from <Anbieter>“, nicht angenommen „<Anbieter> doesn't accept this key right
  now“, unbestätigt **gesperrt** mit „Key stored, not confirmed yet“ (J3 = 1: ein Job braucht einen bestätigten Key).
- „Download full scene“: der Link der Quelle mit Tooltip „Download at the provider“, wie bei gelisteten Einträgen.
- Fehlertexte am Job: §2.7. Annahme `409`/`503`: die Texte aus §2.5.
- Ergebnis aus Key-Daten: „Share“ gesperrt mit „Results from data that needs your own key can't be shared yet“; im
  Layer-Manager sonst wie jedes Ergebnis.
- Schätzung: „Reads about <n> GB at <Anbieter> with your key“ unter der Laufzeit.
- Leitfaden: Zeile „Unlock“ (Absatz zu Download und Processing) und eine Zeile zu „Share“ ergänzt.

---

## 3. Gesamtprobe (Ersatz für M6-35 PR 2, J12)

Overlay `keys` wie M5-47 §4.3, erweitert; **kein echter Key, keine echte Quelle**, nur Silo als S3-Fixture des
synthetischen Anbieters `probe` und die synthetische Szene aus M5-47.

- **Neu im Overlay:** `worker` aus `earthx-stack-probe-worker:local` (Ziel `worker` des Branches) im internen Netz
  `probe`, mit dem Socket-Volume zu `api`; ein **zweiter Silo** (`store.probe.invalid`, dasselbe Image per Digest wie der
  erste, also innerhalb der Erweiterung von F7 vom 19.12.2026) als Objektspeicher der Probe, Bucket und Schlüssel als
  Wegwerfwerte; `api` signiert Downloads für ihn, der Proxy der Probe leitet `/probe-store/*` nur dorthin. Kein `tiler`
  (Ergebnisse aus Key-Daten kommen über `api`, §2.10).
- **`setup-keys`** legt zusätzlich den Bucket der Ergebnisse an.
- **Browser-Schritte J-K1 bis J-K8** (Entwurf, Texte mit PR 2):
  1. Anmelden, Key `AKIAPROBEGUELTIG0001` speichern (bestätigt), „Process“ mit einem kleinen Operator auf der Szene:
     Job läuft, Ergebnis als Ebene, Schachbrett lagerichtig.
  2. „Download crop“: Export-Job, ZIP mit `ATTRIBUTION.txt`.
  3. „Share“ am Ergebnis gesperrt mit Tooltip; Ergebnis-Link in einem zweiten Browser ohne Sitzung: `403`.
  4. Job starten, während er läuft „Remove key“: Job endet mit „Stopped: the key for Probe Space Agency was removed.“
  5. Key neu speichern, Job starten, Schritt `renew` während des Laufs: „Probe Space Agency rejected the key during the
     job. …“; der Key bleibt gespeichert (H23 zählt).
  6. Job mit unbekanntem Key `AKIAPROBEUNBEKANNT01` (gespeichert als unbestätigt): „Process“ gesperrt mit „Key stored,
     not confirmed yet“.
  7. Zwei Jobs desselben Kontos zugleich: der zweite wartet, bis der erste endet (§2.8).
  8. „Delete account“ (D9): Endblock zählt `0` Jobs, `0` Läufe, `0` Keys des Kontos.
- **`check-keys`** sucht die Fangwerte zusätzlich in den Logs von `worker` und im Objektspeicher der Probe, zählt die
  Öffnungen am Socket und die Tickets ohne Öffnung.
- Blöcke: `m5-48-keys-start`, `m5-48-step-renew`, `m5-48-keys-end` als `local-check`-Blöcke in diesem Plan mit PR 2,
  Aufruf `scripts/local-check.ps1 -Pr <PR 2> -Name …`; Kopf jedes Blocks mit der Ausnahme F7 und ihrer Erweiterung vom
  19.12.2026 wie M5-47 §4.3.
- M6-35 bekommt einen Nachtrag: PR 2 entfällt, D9 mit Jobs prüft diese Probe.

---

## 4. Tests (Fehlerfälle, falsche Eingaben, zweckfremde Nutzung)

- **Socket (`api`):** Ticket gültig → Werte; falsches, verbrauchtes, fremdes (anderer Lauf, Versuch oder Eigentümer)
  und abgelaufenes Ticket (über 30 s) → `credential_missing`, gleiche Antwort; Lauf nicht `running` oder Lease
  abgelaufen; Lauf ohne `key_provider`, Konto ohne Key, Key eines anderen Anbieters; Zeile über 1 KiB, kein JSON, zu viele
  Verbindungen, langsamer Absender (Frist); zwei `api`-Prozesse öffnen dasselbe Ticket nur einmal.
- **Hülle:** kein Kind ohne Key; `api` weg → `key_unreachable` und Rückkehr in die Queue; die Nachricht `key` nie im
  Log (Spion am Logger); Kind antwortet nicht auf `key` → Ende nach 10 s.
- **Kind und Kern:** Lauf mit Key gegen den Fixture-Server aus M5-46 (Signatur am Key-Host, keine an einem anderen Host
  des Rezepts); Key-Datensatz ohne `credential` scheitert vor dem ersten Lesen; `KeyLimits` des Kinds: nie mehr als 2
  gleichzeitige Bereiche; Ablehnung mit Wiederholung, `credential_rejected` und `credential_unknown`.
- **Queue:** ein Key-Lauf je Konto und Anbieter; zwei Konten laufen zugleich; Ticket je Versuch neu; `run_key:owner` und
  `cache_key:owner` (kein Treffer über Konten, Treffer im selben Konto).
- **Annahme:** jede Zeile von §2.5; Sperre G5 (zwei Annahmen in 10 min, eine Prüfung).
- **„Remove key“ während des Laufs:** wartender und laufender Lauf enden mit `credential_removed`; „Update key“ bricht
  nichts ab.
- **Ergebnisse:** `tiler` sperrt `keyed: cdse` vor dem Lesen; `/keyed/results/` nur für den Eigentümer; Permalink und
  Bündel `409`; Download-Link nach ID ohne Sitzung `403`.
- **Importregeln und Ausnahme:** `lint-imports`; nur `jobs/key_socket.py` öffnet einen Socket, nur `AF_UNIX`.
- **Fangwerte:** §2.13; ausdrücklich nicht im Log, in der Auftragskopie (Queue, `recipe.json`), im Ergebnis
  (Dateien, Metadaten, `provenance.json`), in Cache-Schlüsseln (`run_key`, `cache_key`, Kopf- und Blockcache) und im
  Audit (`key_used`, `key_rejected`). **Konto löschen:** §2.14.
- **Compose:** Socket-Volume nur an `api` und `worker`, kein Port, Rechte; Healthchecks (§2.1).
- **Nur ein Socket (Auflage J1):** ein AST-Test über `backend/earthx`: Verbindungen zu einem Socket (`socket.socket`,
  `AF_UNIX`, `asyncio.open_unix_connection`, `socket.create_connection`) öffnet nur `jobs/key_socket.py`, einen
  Unix-Socket bindet nur `api/key_socket.py`; `socket.gethostname` in `jobs/worker.py` und der Resolver in `gateway`
  bleiben, wie sie sind.
- **Registry:** `job_connections_per_key` fehlt, ist 0, ist ≥ `connections_per_key`; `results_shareable: false`.

---

## 5. Dateien, Schnitt, Läufe

### 5.1 Dateien (Schätzung)

| Datei | Änderung | PR |
|---|---|---|
| `backend/earthx/api/key_socket.py` (neu), `api/main.py`, `identity/keys.py` | Socket, Öffnen, Meldung einer Ablehnung, Audit `key_used` | 1 |
| `backend/earthx/jobs/key_socket.py` (neu), `worker.py`, `child.py`, `queue.py`, `submit.py`, `owners.py` | Ticket, Abholen, Nachricht `key`, Fehlerarten, Regel je Konto, `run_key:owner` | 1 |
| `backend/earthx/processing/core.py`, `processing/keyed.py` (neu), `readers/keyed.py`, `access/resolve.py` | `credential` als Argument, `child_via` | 1 |
| `backend/earthx/api/intake.py`, `keys_route.py`, `keyed_tiles.py` | Prüfung vor dem Job, Abbruch bei „Remove key“, `op` frei (J9) | 1 |
| `backend/earthx/catalog/migrations/0xx_keyed_runs.sql` | `key_provider`, `key_ticket_sha`, Recht der Rolle; Audit-Art `key_used` | 1 |
| `backend/catalog/providers.yaml`, `catalog/providers.py` | `job_connections_per_key`, `results_shareable: false` | 1 |
| `compose.prod.yaml`, `docker-compose.yml` | Socket-Volume für `api` und `worker` | 1 |
| `backend/earthx/objectstore/results.py`, `api/result_tiles.py`, `jobs/permalinks.py`, `jobs/bundles.py` | Marke `keyed` am Ergebnis, Sperre im `tiler`, kein Permalink und kein Bündel mit Ergebnis (damit nach PR 1 nichts teilbar ist) | 1 |
| `backend/earthx/api/keyed_tiles.py`, `processing_route.py` | `/keyed/results/` für den Eigentümer, Download-Links nur mit Sitzung (§2.10) | 2 |
| `frontend/src/keyedAccess.ts`, `ViewBar.tsx`, `LayerDownload.tsx`, `ProcessingPanel.tsx`, `processingStore.ts`, Tests | §2.15 | 2 |
| `deploy/probe/compose.keys.yaml`, `deploy/probe/keys/*`, `scripts/stack-probe.ps1` | Gesamtprobe §3 | 2 |
| `backend/tests/…` | §4 | 1, 2 |
| `docs/…` | `adr/0034` Nachträge (§5.4, §5.5, §6.4, §7.2, §7.3), `KLAERUNGEN` B8 (nach J2), `architekturplan.md` 3.1, M6-35, Leitfaden, `docs/lokale-pruefung.md`, Log | 1, 2 |

### 5.2 Schnitt (J14)

| PR | Inhalt | Richtwert [A] |
|---|---|---|
| **PR 1** (eigener `claude/`-Branch von `main`, Otto 23.12.2026) | Weg des Keys bis zum fertigen Ergebnis: Migration, Socket in `api` und `jobs`, Tickets, Kind und Kern mit `credential`, Grenze je Key, Fehlerarten, Prüfung vor dem Job, Abbruch bei „Remove key“, `run_key:owner`, `op` unter `/keyed/`, Compose; Sperre der Ergebnisse im `tiler`, kein Permalink oder Bündel mit Ergebnis; Fangwert-Tests mit Fixture-Server | Code ~650, Tests ~850 |
| **PR 2** (weiterer `claude/`-Branch, von `main` nach dem Merge von PR 1) | `/keyed/results/` und Download-Links für den Eigentümer, Download, Oberfläche, Leitfaden, Gesamtprobe mit Blöcken, Nachtrag M6-35 | Code ~450, Tests ~550 |

Beide über dem Richtwert von 400; den größten Teil machen Tests aus. Nach PR 1 nimmt `api` Jobs mit Key an, die
Oberfläche sperrt sie aber noch (`KEYED_LATER`), bis PR 2 kommt. Ein Ergebnis aus Key-Daten, das ein API-Client schon
nach PR 1 erzeugt, ist nur über den Job seines Kontos erreichbar, nie über den `tiler` oder einen Permalink.

### 5.3 Läufe in der Sitzung

Nacheinander, Pfade sortiert, nie zwei Läufe gleichzeitig: die neuen und geänderten Tests unter
`backend/tests/catalog/`, `backend/tests/earthx/api/`, `backend/tests/earthx/jobs/`, `backend/tests/earthx/processing/`,
`backend/tests/earthx/readers/`, `backend/tests/integration/` (Jobs mit Key, Fangwerte), `test_module_boundaries.py`,
`test_no_outbound_outside_gateway.py`, `test_plans_layout.py`, `test_decision_log_format.py`; bei Dateien unter
`deploy/` immer auch `backend/tests/test_deploy_setup.py` (dazu `test_deploy_probe.py`, `compose/test_compose_prod.py`);
`ruff check backend`; `PYTHONPATH=backend lint-imports --config .importlinter`; im Frontend `npx tsc -b --pretty false`,
`npm run lint`, Vitest der geänderten Dateien. Die volle Suite prüft die CI.

### 5.4 Abhängigkeiten und `.github/`

- **Keine neue Abhängigkeit:** Socket und JSON aus der Standardbibliothek.
- **Nichts unter `.github/`:** kein neues Secret im Worker (J1 = 1), also kein Platzhalter in `ci.yml`; die Probe läuft
  nur bei Otto. Mit J1 = 3 bräuchte `ci.yml` Platzhalter für S29 und die neue Rolle am Worker: dann frage ich vorher.

---

## 6. Fragen an Otto

**Beantwortet (Otto, 23.12.2026): J1–J15 = 1, die Empfehlung; Auflagen zu J1 und Ergänzungen zu J2, J6 und J7 in §9a.**

**J1 — Wer öffnet den Key eines Laufs (T2, T13; offen seit 19.12.2026)?**
1. `api` über einen Unix-Socket nur zwischen `api` und `worker`, mit Einmal-Ticket je Versuch in der Zeile des Laufs;
   S29 bleibt allein in `api`, der Worker bekommt weder S29 noch `identity` (§2.1) **(Empfehlung)**
2. Ein eigener kleiner Dienst `key-opener` mit S29 und enger Datenbankrolle, sonst wie 1 (S29 in zwei Diensten, ein
   Container mehr)
3. Der Worker hält S29 und liest `identity.user_key` selbst (Nachtrag wörtlich; ein Einbruch in den Worker öffnet alle
   Keys)
4. Keine Cloud-Jobs mit Key; nur der lokale Runner (W4)

**J2 — Importkante `jobs → identity`?**
1. Mit J1 = 1 bleibt sie verboten; neu nur die Ausnahme „Socket `jobs → api` zum Öffnen des Keys“ als Nachtrag in
   `KLAERUNGEN` B8 und in `architekturplan.md` 3.1, mit Test, dass nur `jobs/key_socket.py` einen Socket öffnet
   **(Empfehlung)**
2. Mit J1 = 3: Kante nur zu `identity.user_keys` und `identity.run_keys`, Vertrag wie beim `runner`
3. Kante zu ganz `identity` (wie `adr/0034` F3)

**J3 — Prüfung vor dem Job, unbestätigter Key?**
1. Prüfung bei der Annahme nach H22/H23 mit Sperre G5 (§2.5); nur ein bestätigter Key nimmt einen Job an, unbestätigt
   `409` „Key stored. Not confirmed by <Anbieter> yet.“; Ablauf vor dem Ende `409` **(Empfehlung)**
2. Wie 1, aber unbestätigt angenommen; der Lauf scheitert gegebenenfalls mit `credential_unknown`
3. Keine Prüfung, nur der Status aus der Datenbank

**J4 — Key während des Laufs entfernt?**
1. „Remove key“ bricht wartende und laufende Key-Läufe des Kontos bei diesem Anbieter ab (`credential_removed`); „Update
   key“ bricht nichts ab **(Empfehlung)**
2. Laufende Läufe enden mit dem Key, den sie haben; nur der nächste Start fehlt (Nachtrag wörtlich)

**J5 — Key während des Laufs abgelehnt?**
1. Einmal über neue Verbindung wiederholen (H24); dann `credential_rejected` (nicht wiederholbar) bzw.
   `credential_unknown` (einmal wiederholbar); die Hülle meldet den Code über den Socket, `api` prüft nach H23; der
   Worker löscht und sperrt nie **(Empfehlung)**
2. Wie 1 ohne Meldung an `api`; geprüft wird erst beim nächsten `GET /keys`
3. Jede Ablehnung beendet den Lauf ohne Wiederholung, keine Unterscheidung der Codes

**J6 — Teilung der 4 Verbindungen je Key?**
1. Fest: Kacheln 2, Jobs 2 (`job_connections_per_key` in `providers.yaml`), höchstens ein Key-Lauf je Konto und
   Anbieter zugleich **(Empfehlung)**
2. Zähler je Konto und Anbieter in Postgres für `api` und Worker (exakt, eine Datenbankrunde je Bereich)
3. Kacheln 3, Jobs 1

**J7 — Ergebnisse aus Daten mit Key (Vorgabe: privat bis zur Antwort des Anwalts)?**
1. `cdse.results_shareable: false`; `false` heißt nur das Konto des Eigentümers; Kacheln über `api` mit Prüfung des
   Eigentümers, `tiler` sperrt solche Ergebnisse; keine Links nach ID, kein Permalink oder Bündel mit Ergebnis; „Share“
   gesperrt (§2.10) **(Empfehlung)**
2. `false` wie `adr/0034` §7.2: jedes Konto mit gültigem Key desselben Anbieters
3. `results_shareable` bleibt `true` (H5)

**J8 — Download mit Key?**
1. „Download crop“ und Download einer Ebene immer als Export-Job; „Download full scene“ bleibt ein Link zur Quelle
   **(Empfehlung)**
2. Zuschnitt zusätzlich synchron unter `/keyed/` in `api` (mit dem Größendeckel des `tiler`; Speicher von `api`)
3. Wie 1, dazu ganze Szenen als Export-Job ohne AOI (COG der Messdateien, ohne Annotation)

**J9 — Operatoren an Kacheln unter `/keyed/` (Vorschau, `architekturplan.md` 7.3)?**
1. Mit M5-48 frei, gleiche Schritte wie jede Kachel unter `/keyed/` **(Empfehlung)**
2. Bleiben `409` bis zu einer eigenen Aufgabe

**J10 — Lauf und Cache?**
1. Key-Läufe nie über Konten geteilt (`run_key:owner`), Cache-Treffer nur im selben Konto, Kennzeichen als Spalte
   `key_provider` statt Feld im Rezept (§2.9) **(Empfehlung)**
2. Wie 1, aber gar kein Cache für Key-Läufe
3. `requires_key` im Rezept wie `adr/0034` §5.5 (neue Fassung des Rezepts)

**J11 — Kern-Dumps und Speicher des Kinds?**
1. `RLIMIT_CORE` 0 im Kind eines Key-Laufs, sonst nichts Neues (§2.3) **(Empfehlung)**
2. Zusätzlich das Kind eines Key-Laufs unter eigenem Nutzer (Rechte am Arbeitsverzeichnis, mehr Bau im Image)
3. Nichts

**J12 — Gesamtprobe?**
1. Overlay `keys` um `worker` und einen zweiten Silo als Objektspeicher erweitern (dasselbe Image per Digest), Schritte
   J-K1–J-K8; ersetzt M6-35 PR 2, D9 zählt Jobs, Läufe und Keys (§3) **(Empfehlung)**
2. Eigenes Overlay `jobs` neben `keys` (`stack-probe.ps1` nimmt dann mehrere Overlays)
3. Garage als Objektspeicher wie im lokalen Stack (neues Image, Erweiterung von F7)

**J13 — Texte (Englisch, §2.5, §2.7, §2.15)?**
1. Wie vorgeschlagen; Sperrgründe als Tooltip ohne Punkt, Meldungen mit Punkt, „Update it“ wie im Leitfaden
   **(Empfehlung)**
2. Kürzer: nur „Key for <Anbieter> rejected“, „Key for <Anbieter> removed“, „No key for <Anbieter>“

**J14 — Schnitt?**
1. PR 1 Backend bis zum fertigen Ergebnis, PR 2 Ergebnisse privat, Download, Oberfläche, Gesamtprobe (§5.2)
   **(Empfehlung)**
2. PR 1 mit Ergebnissen privat (Backend vollständig), PR 2 nur Oberfläche und Gesamtprobe

**J15 — Audit der Nutzung durch Jobs?**
1. Jedes Öffnen am Socket schreibt `key_used` mit Anbieter und Zeit an das Konto, ohne Lauf, Datensatz oder Fläche
   **(Empfehlung)**
2. Kein Audit; nur `key_rejected` wie heute

---

## 7. Nicht in M5-48

SLC und weitere CDSE-Datensätze; Kalibrierung aus der Annotation (M5-31, DS-05d); Keys anderer Anbieter (M6-28);
Kosten in Geld vor dem Job (nur AWS, M6-28 §7); Socket über mehrere Rechner; getrennte Pools für Key-Daten und
Egress-Proxy (M6); Ebenen nach dem Neuladen (M6-39); lokaler Runner mit Key (bleibt nach `adr/0027` F4).

## 8. Quellen im Repo [P]

`adr/0034` §3, §5.4, §5.5, §6, §7, §9, §10, §13; `docs/plans/m5/m5-47-kacheln-mit-key.md` §1, §3.4, §3.7, §3.8, §3.11,
§6.6, §9a; `docs/plans/m6/m6-35-lokale-gesamtprobe.md` §2.3, §3; `docs/plans/m6/m6-28-key-arten-clms-aws.md` §7;
`architekturplan.md` 3.1, 6.4, 7.3, 11; `.importlinter`; `compose.prod.yaml` (`api`, `worker`, Secrets);
`backend/earthx/jobs/worker.py`, `child.py`, `queue.py`, `submit.py`, `owners.py`, `source_hosts.py`;
`backend/earthx/api/intake.py`, `keyed_tiles.py`, `key_lock.py`, `result_tiles.py`, `processing_route.py`;
`backend/earthx/identity/user_keys.py`, `keys.py`; `backend/earthx/readers/credential.py`, `keyed.py`, `key_limits.py`;
`backend/earthx/processing/core.py`; `backend/catalog/providers.yaml`; `frontend/src/keyedAccess.ts`,
`components/ViewBar.tsx`, `LayerDownload.tsx`; `deploy/probe/compose.keys.yaml`; `docs/ui/leitfaden.md` §2.

## 9a. Antworten (Otto, 23.12.2026)

**J1–J15 = 1** (Empfehlung), mit diesen Auflagen und Ergänzungen:

- **J2 = 1 ist die Freigabe** der Ausnahme „Socket `jobs → api` zum Öffnen des Keys eines Laufs“. Eingetragen als
  „Nachtrag Otto 23.12.2026“ in `KLAERUNGEN` B8 und `architekturplan.md` 3.1. Es gibt **keine weitere Kante und keinen
  weiteren Socket**; `jobs → identity` bleibt verboten.
- **Auflagen zu J1:**
  1. Das Ticket ist an Lauf, Versuch und Eigentümer gebunden, gilt einmal und nur kurz: das Ticket zum Öffnen **30 s**
     ab dem Abholen (§2.1). `api` verweigert das Öffnen, wenn der Lauf nicht vom Worker abgeholt und laufend ist
     (`status = 'running'`, Lease nicht abgelaufen).
  2. Der Socket liegt in einem eigenen Volume nur für `api` und `worker`, mit Rechten nur für deren Nutzer, ohne Port im
     Netz. Der Job `compose-topology` prüft das (über die Healthchecks, §2.1).
  3. Tests: falsches, verbrauchtes, fremdes und abgelaufenes Ticket werden abgelehnt. Der Key erscheint weder im Log
     noch in der Auftragskopie, im Ergebnis, im Cache-Schlüssel oder im Audit. Nur `jobs/key_socket.py` öffnet einen
     Socket (§4).
- **J6:** Wird die Karte während eines Key-Laufs spürbar langsamer (2 statt 4 Verbindungen für Kacheln), kommt das als
  eigene Frage wieder.
- **J7:** Nach der Antwort des Anwalts (R28 der Agenda in `docs/plans/m6/m6-12-oeffentlicher-betrieb.md` §5,
  `docs/go-live.md` V12) wird `results_shareable` neu entschieden.
- **Schnitt:** Bau-PR 1 auf einem neuen `claude/`-Branch von `main` nach dem Merge dieses Plan-PRs, nicht im selben PR.

## 9b. Stand nach Bau-PR 1 (24.12.2026)

Gebaut wie §2 und §9a, mit diesen Abweichungen und Präzisierungen. Jede ist im Code getestet; offen sind nur J16 und
J17 unten.

- **Rolle der Jobs (§2.1, letzter Punkt):** Geprüft: `worker` und `api` verbinden sich heute mit **derselben**
  Datenbankrolle (`PGUSER` aus `POSTGRES_USER`, `docker-compose.yml` und `compose.prod.yaml`). Ein `REVOKE INSERT` auf
  `earthx_run` für den Worker geht damit nicht. Statt dessen **signiert `api` die Freigabe eines Laufs**:
  HMAC-SHA256 über Konto, Anbieter und Ende (24 h), unter einem Schlüssel, den HKDF aus S29 ableitet
  (`identity/user_keys.py::grant`, Kontext `earthx/run-grant/1`). Die Zeile hält nur die Signatur (`key_grant`) und das
  Ende (`key_grant_until`). `api` öffnet einen Key nur, wenn die Signatur zu Konto und Anbieter des Laufs passt. Ein
  Einbruch in den Worker kann Zeilen schreiben, aber keine Freigabe für ein fremdes Konto erfinden; er reicht damit so
  weit wie in §2.1 Option 1 beschrieben (Läufe, die `api` schon angenommen hat). Siehe J16.
- **Version des Items bei der Annahme (§2.9):** Für einen Key-Lauf fragt `api` keinen `HEAD` am Key-Host (ohne Key
  wäre das ein anonymer Zugriff dort). Die Fassung im Cache-Schlüssel kommt nur aus der Angabe des Items selbst
  (`file:checksum` aus STAC); fehlt sie, gibt es für diesen Auftrag keinen Treffer aus einem früheren Lauf, und der
  Lauf liest neu.
- **Healthcheck des Workers (§2.1):** Er prüft den Ordner des Sockets (Verzeichnis, kein Link, nicht offen für andere,
  `& 0o007 == 0`), nicht die Antwort von `api`. Sonst hinge die Gesundheit des Workers an der von `api`, und ein
  Neustart von `api` stoppte den Worker. `api` meldet `503` an `/health`, solange der Socket nicht mit 0660 in einem
  solchen Ordner gebunden ist.
- **Volume:** `key-socket` an `/run/earthx/keys`, nur an `api` und `worker`, in beiden beschreibbar (`api` bindet,
  der Worker verbindet sich). Der Einhängepunkt entsteht im Image mit `mkdir -m 0770`; ein neues Volume übernimmt
  Besitzer und Rechte. Beide Dienste laufen im Image heute als root, die Gruppe ist also die von root. Hier lief kein
  Docker-Daemon: Ob die Rechte im Container stimmen, prüft erst `compose-topology` in der CI.
- **„Nur `jobs/key_socket.py` öffnet einen Socket“ (Auflage J1.3):** So gelesen, dass nur dort eine Verbindung
  aufgebaut wird. `api/key_socket.py` bindet den Socket (`start_unix_server`), das ist die andere Seite derselben
  Ausnahme. Der AST-Test `tests/earthx/test_sockets_of_their_own.py` lässt genau diese beiden zu, dazu
  `socket.gethostname` und den Resolver von `gateway`.
- **Permalinks:** Ein Permalink hält Auftrag und Ansicht, nie ein Ergebnis (`PermalinkView`). Es gibt dort nichts zu
  sperren; ein Permalink mit einem Auftrag auf CDSE bleibt möglich (§2.10).
- **Bündel:** `POST /bundles` mit einem Job aus Daten mit Key: `409` „a result made with your own key can't go into a
  bundle“. Ohne Konten (`EARTHX_ACCESS` nicht `accounts`) gehört ein Job mit Key niemandem: `404` wie für einen
  fremden Job. Anlegen lässt er sich ohne Konten ohnehin nicht.
- **`tiler`:** `403` mit `X-EarthX-Locked` und `no-store` für Kachel, TileJSON und Statistik eines solchen Ergebnisses,
  bevor ein Byte gelesen wird. Die Marke steht als Metadatum `keyed: <provider>` am Objekt (nicht in `FILES_META`, das
  der `tiler` nicht liest); der `HEAD`, den der `tiler` ohnehin macht, liefert sie mit.
- **Provenienz:** `recipe.json` bekommt `provenance.access: {"via": "user_key", "provider": "cdse"}`, vom Kind des
  Exports und von `api` gleich. Ohne Key bleibt die Datei Byte für Byte, wie sie war.
- **Crawler-Seite:** `deploy/proxy/about/crawler.html` nennt den neuen Leseweg `earthx.readers.keyed:child_via` unter
  „Data files of those datasets … when a visitor orders a cut-out or a computation“. Das verlangt der Test der Seite.
  Dass mit dem Key eines Nutzers gelesen wird, sagt die Seite nicht (schon seit M5-47 nicht). Siehe J17.
- **Probe:** `deploy/probe/keys/prepare.py` setzt für den Anbieter der Probe `job_connections_per_key: 1` (bei 2
  Verbindungen); ohne das Feld lud die Registry der Probe nicht mehr.
- **`quota_exhausted`:** nicht gebaut, wie §2.7.

### Neue Fragen

**J16. Eigene Datenbankrolle für den Worker?** Heute teilen `api` und `worker` eine Rolle; die signierte Freigabe oben
ersetzt das `REVOKE`.

1. Signierte Freigabe genügt; keine eigene Rolle in M5-48 (**Empfehlung**: schützt dasselbe, braucht kein neues Secret
   und keine Änderung an `ci.yml`)
2. Eigene Rolle `earthx_jobs` ohne `INSERT` auf `earthx_run`, als eigene Aufgabe nach M5-48 (neues Secret S-Nummer,
   Platzhalter in `ci.yml`, Rechte aller Tabellen der Jobs)
3. Beides: Freigabe jetzt, Rolle später

**J17. Satz zu Keys auf der Crawler-Seite?** Die öffentliche Seite sagt „We do not log in“. Gelesen wird mit dem Key
eines Nutzers, auf seinen Auftrag, bei dessen Anbieter.

1. Ein Satz mit PR 2, etwa „With a visitor's own key, we read the files of a dataset that needs one, at its provider,
   only when that visitor asks for them.“ (**Empfehlung**)
2. Nichts ändern
3. Eigener Abschnitt mit den Anbietern aus `providers.yaml`

### Antworten (Otto, 24.12.2026)

- **J16 = 1:** Die signierte Freigabe reicht für M5-48. Eine eigene Datenbankrolle für den Worker nimmt Otto als
  Folgeaufgabe auf; sie gehört nicht zu M5-48.
- **J17 = 1:** Der Satz zu Keys auf der Crawler-Seite kommt mit PR 2.
- **J1.3:** Die Auslegung gilt: `jobs/key_socket.py` verbindet sich, `api/key_socket.py` bindet; beide gehören zur
  selben Ausnahme (`KLAERUNGEN` B8, Nachtrag Otto 23.12.2026).
- **Rechte des Socket-Volumes:** Im echten Container prüft sie `compose-topology` in der CI. Dazu bekommt die
  Gesamtprobe von PR 2 (§3) einen Schritt, der im laufenden Container Ordner und Socket prüft: Rechte (0770 und 0660),
  Eigentümer und kein Zugriff aus einem anderen Dienst als `api` und `worker`.
- **PR 2** baut auf dem Stand von A27 PR 2 auf, falls der zuerst gemergt ist (`DownloadDialog.tsx`, Leitfaden §2).

## 9c. Stand nach Bau-PR 2 (25.12.2026)

Gebaut wie §2.10–§2.15 und §3, mit diesen Abweichungen und Präzisierungen. Jede ist im Code getestet; offen sind nur
J18 und J19 unten.

- **Kacheln eines Ergebnisses mit Key (§2.10):** `api` liefert sie unter `/keyed/results/<id>/…`, nur mit der Sitzung
  des Eigentümers (`api/keyed_results.py`). Ob ein Konto ein solches Ergebnis besitzt, fragt `api` über den Index der
  Eigentümer der Jobs (`jobs.submit.owns_keyed_result`) und merkt sich ein Ja für 60 s. Jeder Fehlschritt (keine
  Sitzung, fremdes Konto, Ergebnis ohne Key, abgelaufen) antwortet gleich mit `404`, wie die Kacheln mit Key aus M5-47
  (K8). Das Ergebnisdokument verlinkt die Kacheln dort; der Proxy leitet `/keyed/*` schon an `api`.
- **Dateien eines Ergebnisses mit Key:** `GET /processing/jobs/<id>/results/<datei>` öffnet sich nur der Sitzung des
  Eigentümers, sonst `404` (§3 nannte `403`; gleich wie oben, damit der Status nichts über ein fremdes Ergebnis sagt; **angenommen, Otto 25.12.2026**).
  Für Jobs ohne Key bleibt der Link für jeden mit der ID, wie bisher.
- **Fehlertexte am Job (§2.7):** mit dem Titel des Anbieters, genau die Texte aus §2.7; eine Fehlerart mit Key an
  einem Lauf ohne Key heißt „unknown“.
- **Oberfläche (§2.15):** `KEYED_LATER` entfällt (`frontend/src/keyedAccess.ts`). „Process“, „Download crop“ und der
  Download einer Ebene wollen einen bestätigten Key (J3 = 1). „Download crop“ ist bei solchen Daten sofort ein
  Export-Job: der Dialog fragt den `tiler` nicht erst, er sperrt solche Daten ohnehin. „Download full scene“ und der
  Download einer Ebene ganzer Szenen sind der Link „Source“ des Eintrags (`earthx:source.page_url`, nur `https://`),
  gleich welcher Key. Texte und Prüfungen in `docs/ui/leitfaden.md`, Zeile „Unlock“ und §10.
- **„Share“ (§2.15):** als „Download all (ZIP)“ einer Gruppe von Jobs gelesen, denn ein Bündel liest seine Teile allein
  mit ihrer ID. Gesperrt mit „Results from data that needs your own key can't be shared yet“, sobald ein fertiger Teil
  ein Ergebnis mit Key ist. Der Permalink eines Auftrags bleibt (§2.10, §9b). Siehe J19.
- **Crawler-Seite (J17 = 1):** der Satz aus J17 vor „We do not log in“.
- **Gesamtprobe (§3):** wie unten. Abweichungen vom Entwurf in §3:
  - Kein neuer Port. Die signierten Links des Objektspeichers der Probe zeigen auf die Adresse der Basis, die der
    Browser nicht erreicht: Ein Download einer Datei im Browser geht in der Probe nicht. Ob das Export-ZIP
    `ATTRIBUTION.txt` enthält, prüft der Schritt `results` im Objektspeicher. Siehe J18.
  - J-K5 nimmt den Schritt `reject` (neues Secret in Silo, ohne die Zeiten zurückzustellen) **vor** dem Job: Die
    Prüfung der letzten zehn Minuten steht, der Auftrag wird angenommen, und das Kind wird beim Lesen abgelehnt. Das
    geht denselben Weg wie eine Ablehnung mitten im Lauf und hängt nicht an der Zeit, die ein Job braucht.
  - J-K4 und J-K7 aus §3 sind ein Schritt: Zwei Jobs desselben Kontos, der zweite wartet (§2.8), dann „Remove key“.
  - Der Objektspeicher hat keine Regeln zum Ablauf (`S3_LIFECYCLE_CHECK=off`, adr/0015 §9.3): Eine Probe lebt eine
    Stunde. Der Worker sagt das einmal im Log.
  - Die Auflage zu M5-47 („kein Worker“) gilt seit J12 = 1 so: Der Worker fragt von sich aus nur nach den Pyramiden der
    Einträge mit einer, und kein Eintrag mit Key hat eine (`test_nothing_of_the_probe_reaches_cdse_by_itself`).
- **Skript der Probe:** `steps.psd1` kennt dazu die Verben `up`, `exec` und `mounts` und die Listen `images` und `logs`
  (`docs/lokale-pruefung.md`, „Schritte für Browser-Schritte“).

### Gesamtprobe mit Jobs (ersetzt M6-35 PR 2)

Overlay `keys` wie M5-47 §4.3, dazu `worker` (Image `earthx-stack-probe-worker:local` aus dem Branch) und ein zweiter
Silo `store` (dasselbe Image per Digest) als Objektspeicher. Kein echter Key, keine echte Quelle. Der Start prüft nach
dem `up` des Workers den Socket (Auflage Otto 24.12.2026): in `api` und `worker` Ordner 0770 und Socket 0660, beide im
Besitz des Nutzers des Dienstes, der Worker darf ihn erreichen; als fremder Nutzer mit dem Volume (`socket-stranger`,
Nutzer 65534, ohne Netz) weder Ordner noch Socket; laufend binden genau `api` und `worker` das Volume ein. Jede Zeile
dazu beginnt mit `ok socket` oder `FEHLER socket` bzw. `Volume key-socket nur in api, worker`.

Voraussetzung wie M5-47: Zertifikat der Probe aus `m6-35-ca` vorhanden und vertraut. Fangwerte wie M5-47 §4.3: erster
Nutzer von Silo `AKIAPROBEGUELTIG0001` / `probe-gueltig-secret-0000-0001`, unbekannter Key `AKIAPROBEUNBEKANNT01` /
`probe-unbekannt-secret-0000-0000`. Im Konto erscheint auch CDSE: dort keinen Key eingeben.

**Start:**

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 620 -Name m5-48-keys-start
```

<!-- local-check:m5-48-keys-start -->
```powershell
# M5-48 PR 2, Gesamtprobe mit Jobs (Plan 9c): wie m5-47-keys-start; dazu baut der Start das Image
# earthx-stack-probe-worker:local (Ziel worker des Branches), startet worker und einen zweiten Silo als Objektspeicher
# im internen Netz probe (kein Port), legt dessen Bucket an und prueft den Socket der Keys in api, in worker und als
# fremder Nutzer. Kein echter Key, keine echte Quelle: im Konto erscheint auch CDSE, dort keinen Key eingeben.
# AUSNAHME von kein up (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung
# Otto 19.12.2026, M5-46 G7): nur das Projekt earthx-stack-probe, seine Images earthx-stack-probe-*, das Image
# pgsty/silo per Digest (wird geladen) und der Ordner probe-ca neben $out (hier nur gelesen). Eigene Volumes und Netze,
# kein Wert aus .env. Ottos Stack bleibt unberuehrt. Ende mit m5-48-keys-end.
& .\scripts\stack-probe.ps1 -Action start -Out $out -Overlay keys
```
<!-- /local-check -->

**Browser-Schritte J-K1 bis J-K8** (Chrome oder Edge; App `https://earthx.localhost`, Basic Auth `probe` / `probe`;
Mailpit `http://127.0.0.1:18026`; Wegwerf-Adresse `konto@probe.invalid`). Die Szene liegt im Golf von Guinea, etwa 1°
bis 2,1° O und 1° bis 2,1° N, Aufnahme 01.06.2024. „Expires on“ bleibt leer.

| # | Otto tut | erwartet |
|---|---|---|
| J-K1 | registrieren wie D2 (M6-35 §10.2); Data catalogue, „Probe keyed dataset“, „Add“, „Unlock“ mit dem ersten Nutzer; Karte zur Szene, AOI als Rechteck über 1,2° bis 1,8° O und 1,2° bis 1,8° N, Zeitraum 01.06.2024 bis 02.06.2024, Suche, die Szene ankreuzen; „Process“, „Whole scene“, eine Berechnung des Panels, „Start job“ | „Key stored.“; „Process“ frei; unter der Schätzung „Reads about … at Probe Space Agency with your key“; der Job endet erfolgreich, sein Ergebnis kommt als Ebene, das Schachbrett lagerichtig im Umriss |
| J-K2 | „Download crop“; im Dialog den Export starten | sofort „Export as job“ mit „Data that needs your own key is cut by a job on the platform, with your key.“ und „Reads about … at Probe Space Agency with your key“; der Export-Job endet erfolgreich. **Nicht** auf den Download klicken (J18); dann Block `m5-48-keys-results` |
| J-K3 | in der Zeile des Jobs aus J-K1 den Link einer Datei kopieren (Rechtsklick); in einem privaten Fenster öffnen (Basic Auth `probe` / `probe`, nicht anmelden) | `404` „there is no such job“ |
| J-K4 | zwei neue Jobs kurz nacheinander, jeder mit „AOI only“ und einer AOI, die noch kein Job hatte (etwa 1,3° bis 1,7° und 1,4° bis 1,6°, je O und N; ein gleicher Auftrag käme aus dem Cache); **innerhalb der ersten Minute** nach dem ersten „Start job“ Panel „Account“, Mülleimer bei „Probe Space Agency“ → „Remove key“ (jeder Job der Probe läuft durch die Wartezeit des Workers, Nachtrag 26.12.2026, mindestens 1 min) | der zweite Job wartet, bis der erste endet (ein Lauf mit Key je Konto und Anbieter, §2.8); nach „Remove key“ endet der wartende Job (und der erste, falls er noch läuft) mit „Stopped: the key for Probe Space Agency was removed.“; „Process“ gesperrt mit „Needs a key from Probe Space Agency“ |
| J-K5 | „Unlock“ mit dem ersten Nutzer; Block `m5-48-keys-reject`; danach **innerhalb von 10 min** ein neuer Job mit „AOI only“ und einer AOI, die noch kein Job hatte (etwa 1,25° bis 1,75°, O und N); danach den Data catalogue schließen und wieder öffnen | der Job wird angenommen und endet nach etwa 1 min mit „Probe Space Agency rejected the key during the job. Update it in the Data catalogue and run again.“; der Key bleibt gespeichert, auch nach dem Neuladen der Seite: „Update key“ mit Schloss zu und rot, Tooltip „Probe Space Agency doesn't accept this key right now“; „Process“ gesperrt mit demselben Text |
| J-K6 | „Update key“ mit dem unbekannten Key | „Key stored. Not confirmed by Probe Space Agency yet.“; „Process“ und „Download crop“ gesperrt mit „Key stored, not confirmed yet“ |
| J-K7 | „Download full scene“ | ein neuer Tab mit `https://www.probe.invalid/collections/probe-keyed` (die Seite lädt nicht, es zählt die Adresse); Tooltip „Download at the provider“ |
| J-K8 | Panel „Account“ → „Delete account“ (wie D9); dann `https://earthx.localhost/keys` | `/keys` antwortet `401`; danach Block `m5-48-keys-end` |

Rückmeldung je Schritt: `J-K<n>: ok` oder `J-K<n>: FEHLER <Kurzfassung>`, dazu `$out\lauf.txt` von Start, Schritten und
Ende. J-K1, J-K5 und J-K6 sind drei Eingaben eines Keys; die Grenze von fünf Eingaben je Stunde hält.

**Schritte während J-K2 und J-K5** (laufendes Projekt; je ein Block):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 620 -Name m5-48-keys-results
```

<!-- local-check:m5-48-keys-results -->
```powershell
# M5-48 PR 2, Schritt results nach J-K2 (Plan 9c): store-results im internen Netz probe zaehlt die Ergebnisse im
# Objektspeicher der Probe, prueft an jeder Datei die Marke der Daten mit dem Key von probe und in jedem export.zip die
# Datei ATTRIBUTION.txt. Es gibt nur Zahlen aus, keinen Namen einer Datei und keine Adresse.
# AUSNAHME (F7 = 1, Otto 18.12.2026, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung Otto 19.12.2026, M5-46
# G7): nur ein Schritt im laufenden Projekt earthx-stack-probe, mit dem Image earthx-stack-probe-search. Ottos Stack
# bleibt unberuehrt.
& .\scripts\stack-probe.ps1 -Action step -Step results -Out $out
```
<!-- /local-check -->

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 620 -Name m5-48-keys-reject
```

<!-- local-check:m5-48-keys-reject -->
```powershell
# M5-48 PR 2, Schritt reject in J-K5 (Plan 9c): step-renew gibt in Silo dem ersten Nutzer ein anderes Secret (der
# gespeicherte Key signiert danach falsch, Silo antwortet SignatureDoesNotMatch). Anders als m5-47-keys-renew stellt er
# keine Zeiten zurueck: Die Pruefung der letzten zehn Minuten steht, der naechste Auftrag wird angenommen.
# AUSNAHME (F7 = 1, Otto 18.12.2026, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung Otto 19.12.2026, M5-46
# G7): nur ein Schritt im laufenden Projekt earthx-stack-probe, mit dem Image pgsty/silo per Digest. Ottos Stack bleibt
# unberuehrt.
& .\scripts\stack-probe.ps1 -Action step -Step reject -Out $out
```
<!-- /local-check -->

**Ende** (auch nach einem Fehler beim Start): wie `m5-47-keys-end`. `check-keys` sucht die Fangwerte in den Logs von
`api`, `auth`, `proxy` und `worker`, in der Datenbank und in jedem Objekt des Objektspeichers der Probe. Es zählt die
Prüfungen von `api` (erwartet: `valid/ok` mindestens 2 aus J-K1 und J-K5, `invalid/signature` mindestens 1 aus J-K5,
`unknown/invalid_key_id` genau 1 aus J-K6; ein Auftrag oder Neuladen mehr als zehn Minuten nach der letzten Prüfung
fragt noch einmal) und die Warnzeilen beider Schalter. Nach J-K8: `identity.user_key: 0 Zeilen`, `Jobs: 0`,
`Laeufe eines Kontos: 0`, `offene Tickets: 0`.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 620 -Name m5-48-keys-end
```

<!-- local-check:m5-48-keys-end -->
```powershell
# M5-48 PR 2, Ende der Gesamtprobe (Plan 9c): wie m5-47-keys-end; check-keys im internen Netz der Probe sucht die
# Fangwerte von J-K1 bis J-K8 in den Logs von api, auth, proxy und worker, in der Datenbank und im Objektspeicher der
# Probe, zaehlt die Pruefungen von api, die Warnzeilen der Schalter, die Zeilen von identity.user_key und was von Jobs,
# Laeufen und Tickets des geloeschten Kontos bleibt; es gibt nur Zahlen und Namen aus. Danach down -v (mit den
# Wegwerf-Secrets, beiden Silo, der Szene und der Katalogkopie unter $out\probe), Entfernen der Images
# earthx-stack-probe-* (auch worker) und des Images pgsty/silo per Digest, Kontrolle nichts uebrig.
# AUSNAHME von kein down (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung
# Otto 19.12.2026, M5-46 G7): nur das Projekt earthx-stack-probe, seine Images earthx-stack-probe-* und das Image
# pgsty/silo per Digest. Zertifikat und Wurzel der Probe bleiben. Ottos Stack bleibt unberuehrt.
& .\scripts\stack-probe.ps1 -Action end -Out $out
```
<!-- /local-check -->

### Neue Fragen

**J18. Download einer Datei im Browser in der Probe?** Ohne neuen Port erreicht der Browser die signierten Links des
Objektspeichers der Probe nicht; `docs/lokale-pruefung.md` erlaubt nur 443 und 18026 („andere Ports fragen neu“).

1. So lassen: Der Schritt `results` prüft das ZIP im Objektspeicher, der Browser lädt in der Probe nichts herunter
   (**Empfehlung**: kein neuer Port; der Weg der signierten Links ist derselbe wie für Ergebnisse ohne Key und dort
   schon getestet)
2. Port `127.0.0.1:8443` am Proxy der Probe für einen eigenen Site-Block, der nur `GET` und `HEAD` an den zweiten Silo
   leitet; die Links signiert `api` dann für `https://earthx.localhost:8443` (mit einem Folge-PR)
3. Die Datei über `api` ausliefern statt über einen signierten Link (ändert den Weg der Ergebnisse, eigene Aufgabe)

**J19. „Share“ bei Ergebnissen mit Key?** Gebaut: „Download all (ZIP)“ einer Gruppe gesperrt, der Permalink eines
Auftrags bleibt (§2.10, §9b, §9c).

1. So lassen (**Empfehlung**: der Permalink hält nur Auftrag und Ansicht, nie ein Ergebnis; wer ihn öffnet, braucht
   selbst einen Key)
2. Auch den Permalink eines Auftrags auf Daten mit Key sperren

### Antworten Otto 25.12.2026 (J18, J19)

- **J18 = 1:** Der Schritt `results` prüft das Export-ZIP im Objektspeicher der Probe; kein neuer Port.
- **J19 = 1 mit Bedingung:** Der Permalink eines Auftrags mit Key enthält keine ID eines Ergebnisses und führt für
  andere nie zu Daten. Wer ihn öffnet, sieht nur den Auftrag (Datensatz, AOI, Einstellungen); die Ebene des Ergebnisses
  kommt für Nicht-Eigentümer nicht (`404` wie die Kacheln); „Process“ zeigt den Hinweis auf den eigenen Key. Dazu ein
  Test.
  - **Schon so:** Ein Permalink hält nur `order` und `view`; Ergebnis, Job, Adresse und signierte URL nimmt er nicht an
    (`test_permalink_route.py`, `TestWhatIsStored`). Kacheln und Dateien eines Ergebnisses mit Key sind für jeden außer
    dem Eigentümer `404` (`test_keyed_results.py`,
    `test_without_a_session_or_for_another_account_it_is_no_result_and_nothing_is_read`; Dateien in
    `test_processing_owner.py`).
  - **Neu nach der Antwort:** Ohne bestätigten Key öffnete der Permalink bisher gar nichts, nur den Fehler „Needs a key
    from …“. Jetzt übernimmt er den Auftrag (Datensatz, Szenen, AOI, Schritte, Ausgabe, Ansicht), sagt den Grund als
    Hinweis, und das Processing-Panel bleibt offen mit „Review“ und „Start job“ gesperrt, im Tooltip und unter den
    Knöpfen derselbe Grund. Das gilt auch, wenn der Key während das Panel offen ist entfernt wird; bisher schloss es
    sich (§9c, Oberfläche). Andere Wege ins Panel bleiben gesperrt („Process“ in der Leiste).
  - **Tests:** `test_keyed_orders.py::test_a_permalink_of_the_order_holds_no_job_or_result_and_shows_another_only_the_order`
    (die Zeile hält nur Auftrag und Ansicht, ein anderer ohne Sitzung liest nur Auftrag, Ansicht und Frist, keine ID
    eines Jobs oder Ergebnisses, kein `href`, kein Key-Host, nichts unter `/keyed/`); `ProcessingShare.test.tsx`,
    „opening a link of an order on data read with the own key (M5-48 J19 = 1)“ (ohne Key, unbestätigt, nicht
    angenommen: Auftrag da, Knöpfe gesperrt mit dem Grund, keine Anfrage an Jobs, Ergebnisse, `/keyed/`, Schätzung
    oder Ausführung; mit bestätigtem Key frei); `ProcessingPanel.test.tsx`, „data read with the own key (M5-48 J3 = 1)“.
- **`404` statt `403` für fremde Ergebnisse:** angenommen.
- **Gesamtprobe:** Otto startet J-K1 bis J-K8 am 25.12.2026 mit den Blöcken oben.

### Nachtrag 25.12.2026: Schätzung für Szenen ohne `gsd` (Gesamtprobe J-K1)

J-K1 der Gesamtprobe sperrte „Start job“ mit „the item does not give the pixel size of asset 'data' (no gsd), so the
job cannot be estimated“. Echte Items von Sentinel-1 GRD bei CDSE sind ebenso nur über GCPs verortet (`proj:code` null,
nur `proj:shape`; M5-47 S1–S6). Auftrag Otto 25.12.2026, umgesetzt:

- **Pixelgröße für die Planung** (`access.crop_rules.asset_pixel_size`, in `ResolvedInput.gsd` des Rezepts): `gsd`
  wie bisher (`asset_gsd`: Asset, `raster:bands`, Item, `sar:pixel_spacing_range`), sonst
  `sar:pixel_spacing_azimuth`, sonst Fußabdruck über `proj:shape` des Assets oder des Items: Wurzel aus der Fläche des
  Fußabdrucks je Pixel, auf den Meter nach oben gerundet (grob; die Fläche, nicht der Umriss, damit eine schräge Szene
  nicht zu groß wird). Andere Nutzer von `asset_gsd` (Download, `tiler`, Export) bleiben, wie sie sind. Das Rezept
  ändert sich nur für Items, die bisher keine Pixelgröße hatten und daher nie geschätzt wurden.
- **Fehlt alles:** weiter die Sperre, jetzt mit dem Satz „This scene does not state its pixel size, so the job cannot be
  estimated.“ (Leitfaden: großer Anfang, ohne Asset-Name). Die konservative Schätzung mit Hinweis wäre ein neuer
  Hinweisweg in Antwort und Panel; für den Fall ohne jede Angabe lohnt das nicht.
- **Item der Probe** (`deploy/probe/keys/prepare.py`): wie ein echtes CDSE-Item ohne `gsd` und ohne SAR-Abstände, mit
  `proj:code: null` und `proj:shape` (2048 × 2048); die Schätzung nimmt den Weg über den Fußabdruck (rund 50 m).
- **Tests:** `tests/earthx/access/test_pixel_size.py` (Reihenfolge, Rundung, schräger Fußabdruck, fehlerhafte Form,
  Geometrie und Abstände); `test_keyed_orders.py::test_the_estimate_sizes_a_scene_without_a_gsd_by_what_it_says` (alle
  drei Wege an der Route der Schätzung) und `::test_a_scene_that_states_nothing_of_its_pixels_is_refused_in_one_sentence`;
  `test_deploy_probe.py::test_the_scene_of_the_probe_states_its_pixels_as_cdse_does_and_the_estimate_sizes_it`.


### Nachtrag 26.12.2026: `store.py` ohne `boto3` (Gesamtprobe, Block `m5-48-keys-results`)

Der Schritt `store-results` brach mit „No module named 'boto3'“ ab; dasselbe hätte `check-keys` am Ende getroffen, das
`store.py` mitliest. Keine Stufe des Images hat `boto3` (mit Absicht, `backend/requirements.txt`), alle haben
`botocore`. `store.py` nimmt jetzt einen Client von `botocore` wie `earthx.objectstore.client`; keine neue
Abhängigkeit, `requirements.lock` unverändert (Auftrag Otto 26.12.2026). Tests in `backend/tests/test_deploy_probe.py`:

- `test_every_import_of_a_script_of_the_probe_is_in_the_image_that_starts_it`: Für jeden Dienst der Probe und ihrer
  Overlays, der ein Skript unter `/probe` startet, und für jeden Schritt `exec <dienst> <datei>` in `steps.psd1` muss
  jeder Import des Skripts (auch der Skripte daneben, die es importiert) im Image vorhanden sein: Standardbibliothek,
  die Pakete aus `requirements.lock` und `earthx` nur mit `PYTHONPATH=/app`.
- `test_the_check_of_the_imports_finds_boto3_and_follows_a_script_beside`: die Gegenprobe mit `boto3`; mit dem alten
  `store.py` schlägt der Test oben mit `store-results` und `boto3` fehl.
- `test_the_results_step_reads_the_store_with_botocore_alone`: der Schritt liest über moto wirklich mit `botocore`.

### Nachtrag 26.12.2026: Wartezeit der Probe (J-K4) und Ablehnung im Job (J-K5)

**J-K4.** Die Jobs der Probe endeten in Sekunden; „Remove key“ erreichte nie einen laufenden Job, und es liefen nie zwei
gleichzeitig. Neu ist ein dritter Schalter der Probe im `gateway` (Auftrag Otto 26.12.2026):
`EARTHX_GATEWAY_PROBE_DELAY_MS`, ganze Millisekunden von 0 bis 60 000. Jede Anfrage an einen Host aus
`EARTHX_GATEWAY_PROBE_HOSTS` wartet so lange, bevor sie gesendet wird, jeder Versuch einzeln. Diese Hosts liegen immer
unter `.invalid`; für jeden anderen Host wirkt der Schalter nicht. Ohne `EARTHX_GATEWAY_PROBE_HOSTS` bricht der Start
ab, ebenso bei einem Wert außerhalb des Bereichs; die Meldung nennt nur den Namen. Der Start warnt einmal mit dem Namen,
wie bei den beiden anderen Schaltern.

- Gesetzt ist er im Overlay `keys` nur beim Worker, mit 30 000. Karte, Schätzung und Prüfung des Keys in `api` bleiben
  schnell.
- Gemessen auf der Szene aus `prepare.py`: Ein Job mit „AOI only“ liest in 2 bis 5 Runden, läuft also 1 bis
  2,5 min. Das liegt weit unter der kleinsten Grenze eines Laufs von 600 s. J-K1 und J-K2 dauern dadurch ebenfalls
  etwa so lange.
- `deploy/check-secrets.sh` lehnt den Schalter auf dem Server ab wie die anderen beiden. `check-keys` erwartet am Ende
  die Warnzeilen aller drei Schalter.
- Tests: `backend/tests/earthx/gateway/test_probe_switches.py` (Wert, Grenzen, Pflicht von
  `EARTHX_GATEWAY_PROBE_HOSTS`, Warnung; `test_only_a_request_to_a_probe_host_waits_and_each_waits_once` mit
  Gegenprobe), `test_deploy_probe.py` (nur der Worker, Dauer und Grenze), `test_deploy_check_secrets.py`.

**J-K5.** Der Job endete richtig, aber das Schloss blieb grün, auch nach dem Neuladen. Ursache: Die Meldung des Workers
ließ `api` den Key über `recheck` prüfen, und das prüft höchstens einmal in 10 min (G5). In J-K5 war der Key wenige
Minuten vorher gespeichert und geprüft worden, also verfiel die Ablehnung. `GET /keys` lieferte den gespeicherten
Zustand `valid`, und der war nach 6 h nicht fällig.

- Jetzt prüft `api` nach der Meldung eines Laufs neu, sobald die letzte Prüfung 1 min alt ist
  (`REPORT_CHECK_EVERY`). Eine Meldung kommt einmal je Versuch, und je Konto und Anbieter liest ein Lauf zur Zeit
  (§2.8). Die Prüfung zählt wie jede andere (H23).
- Liegt die letzte Prüfung weniger als 1 min zurück, vermerkt `api` die Ablehnung ohne Prüfung:
  `SignatureDoesNotMatch` als eine Ablehnung (höchstens eine, egal wie viele Läufe melden), `InvalidAccessKeyId`
  als „nicht bekannt seit“. Gelöscht wird ein bestätigter Key weiter nur nach drei Ablehnungen in Prüfungen über
  30 min.
- In beiden Fällen antwortet `GET /keys` mit `unavailable`. Das Schloss ist zu und rot, mit „Probe Space Agency
  doesn't accept this key right now“, und „Process“ ist gesperrt. Ein Job wird in diesem Zustand nicht angenommen.
  Sobald eine Prüfung frei ist, fragt `GET /keys` wieder; ein Ja beendet den Zustand.
- Tests in `backend/tests/earthx/jobs/test_key_socket.py`: Ablehnung gleich nach einer Prüfung (beide Codes, mit
  Neuladen und späterem Ja), Ablehnung 2 min nach einer Prüfung mit echter Prüfung, viele Ablehnungen ohne Löschen,
  kein Vermerk an einem unbestätigten Key.
- Die Kacheln aus M5-47 fragen bei einer Ablehnung weiter über `recheck` mit den 10 min von G5. Sie lesen ständig, also
  kommt die nächste Ablehnung bald. Daran ändert dieser Nachtrag nichts.

„Download full scene“ bleibt der Link zur Quelle. Ein Download der ganzen Szene über die Plattform wird eine eigene
Aufgabe nach dem Merge (Otto 26.12.2026).
