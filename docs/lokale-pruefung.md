# Lokale Prüfläufe mit einer Zeile

Ein Plan kann einen Prüflauf für Otto mitbringen: einen PowerShell-Block, den Otto nicht aus dem Chat kopiert, sondern mit einer Zeile startet. Das Skript `scripts/local-check.ps1` holt den PR, zeigt den Block, fragt, führt ihn aus und geht zurück auf den alten Branch. Ottos Rechner: Windows PowerShell 5.1, kein lokales Python, alles läuft über `docker compose`.

## Aufruf

Im Wurzelverzeichnis des Repos, mit sauberem Arbeitsstand:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 480
```

`-Name <name>` wählt den Block, wenn die Plan-Dateien des PR mehrere haben. Ohne `-Name` und mit mehreren Blöcken listet das Skript sie auf und bricht ab.

Was das Skript tut, in dieser Reihenfolge:

1. Prüft: Repo-Wurzel, sauberer Arbeitsstand, `gh` angemeldet, kein Harvest-Lauf (weder `lauf.lock` mit lebendem Prozess noch ein Container der Dienste des Profils `harvest`). Sonst bricht es ab. Danach hält es selbst `..\earthx-ausgaben\lauf.lock`, das Lock des Harvest-Laufs, bis zum Schluss: Startest du währenddessen den Harvest, meldet er „Ein Lauf laeuft schon“ und bricht ab. Ein Lock, dessen Prozess nicht mehr lebt, übernimmt es.
2. Merkt sich den aktuellen Branch und die Image-ID jedes Dienstes mit `build:`, liest mit `gh pr view` den Stand des PR und holt einen offenen PR mit `gh pr checkout`. Ein gemergter PR wird nicht ausgecheckt, siehe „Gemergter PR“ unten.
3. Sucht Blöcke in den Dateien `docs/plans/**/*.md`, die der PR ändert. Blöcke in anderen Dateien zählen nicht.
4. Lehnt Blöcke ab, die gegen die Regeln unten verstoßen (Vorprüfung), zeigt den Block und fragt J/N.
5. Setzt die Ausgabe auf UTF-8 und `$out` auf `..\earthx-ausgaben\<pr>-<name>\`. Dieser Ordner liegt neben dem Checkout, nie darin; das Skript prüft es.
6. Führt den Block in einem eigenen PowerShell-Prozess aus und schreibt das Protokoll nach `$out\lauf.txt`. Den ausgeführten Block legt es als `$out\block.ps1` daneben.
7. Wechselt immer zurück auf den gemerkten Branch, auch nach einem Fehler (hat es ausgecheckt). Der lokale Branch des PR bleibt stehen. Danach baut es die Dienste neu, deren Image-ID sich geändert hat (ein Block mit `docker compose run --build` überschreibt das Image gleichen Namens mit dem Stand des Branches), mit `docker compose --profile harvest build <dienste>` aus dem Branch, auf den es zurückgegangen ist; das ist meist `main`. Das alte Image bleibt ohne Namen übrig (`docker image prune`). Zuletzt gibt es das Lock frei.
8. Nennt zum Schluss die Dateien in `$out` mit Pfad. Ein Block, der das Repo verändert hat, ist ein Fehler.

Das Skript ruft selbst keine Quelle ab.

## Gemergter PR

Ist der PR gemergt (`gh pr view <n> --json state`), scheitert `gh pr checkout`, sobald der Branch nach dem Merge gelöscht ist. Das Skript checkt dann nichts aus:

- Es holt `git fetch origin main` und liest die Plan-Dateien, die der PR geändert hat, aus `origin/main` (`git show`). Der Arbeitsstand und der Branch bleiben, wie sie sind; der Weg zurück entfällt.
- Der Kopf der Ausgabe (Fenster und `lauf.txt`) nennt die Herkunft: `PR gemergt, Block von main, Stand <commit>` (der Commit von `origin/main`).
- Der Block steht dort in der Fassung von `main`, nicht in der des Merge-Commits. Gibt es ihn auf `main` nicht mehr, bricht das Skript mit einer klaren Meldung ab (Schritt Suche), bevor es etwas fragt oder ausführt.
- Die Frage J/N, die Vorprüfung, `$out` und alles danach gelten unverändert. Am Inhalt des Blocks ändert das Skript nichts.
- Ein Block, der den Code von `main` braucht, läuft mit dem Code des Branches, auf dem der Arbeitsstand steht; für einen Lauf gegen `main` zuerst `git switch main`.

## Marker

Ein Prüflauf steht im Plan als `powershell`-Block zwischen zwei Markerzeilen, jede am Zeilenanfang:

````text
<!-- local-check:a2a-zaehlung -->
```powershell
# ... der Block ...
```
<!-- /local-check -->
````

- `<name>`: Kleinbuchstaben, Ziffern und `-`, am Anfang kein `-`.
- Zwischen Marker und Fence dürfen Leerzeilen stehen, im Block steht kein weiterer Fence.
- Das Skript liest nur `docs/plans/**/*.md`. Diese Datei zeigt den Marker nur als Beispiel; sie wird nie durchsucht.
- Ein Plan, der das Format erklärt, verlinkt hierher und schreibt den Marker nicht selbst an den Zeilenanfang.

Vorbild für den Aufbau eines Blocks ist `a2a-zaehlung` in `docs/plans/anzeige/a2a-lizenzregeln.md` (§6, dort noch mit dem alten Marker).

## Regeln für Blöcke

- **`$out` ist gesetzt.** Der Block schreibt nur dorthin und legt keine eigenen Pfade an (kein `..\earthx-ausgaben\...` im Block, kein `New-Item` für `$out`). Ins Repo schreibt er nichts; ist der Arbeitsstand danach nicht mehr sauber, meldet das Skript einen Fehler.
- **Der Block liest die lokale Datenbank nur.** Er wendet keine Migrationen des Branches an:
  - kein `docker compose up`, `start`, `restart`, `stop`, `down`, `create`;
  - Container mit Code vom Branch nur mit `docker compose run --rm --no-deps <dienst> ...`, `--no-deps` in derselben Zeile wie `run`. Ohne `--no-deps` startet `run` über `depends_on` den Schritt `catalog-load`, und der wendet die Migrationen des Branches an;
  - `catalog-load`, `pgstac-migrate`, `earthx.catalog.load` und `pypgstac` kommen im Block nicht vor;
  - Postgres läuft schon (aus `main`); der Block liest dort mit `docker compose exec -T postgres psql ...`.
- **Die Vorprüfung** des Skripts prüft diese Regeln zeilenweise als Hilfe für den Autor. Sie ist kein Schloss: Otto liest den Block vor dem J/N.
- Windows PowerShell 5.1: keine `"` innerhalb eines Arguments an native Programme (`docker`, `psql`, `sh -c`); Trenner und Werte ohne Anführungszeichen oder mit `'` im Container-Befehl.
- **PowerShell 5.1.** Keine Syntax erst ab PowerShell 7 (`? :`, `??`, `?.`, `&&`, `||` zwischen Befehlen, `-Parallel`). Fehler mit `throw` melden, nach jedem nativen Befehl `$LASTEXITCODE` prüfen: 5.1 stoppt bei einem Exit-Code ungleich 0 nicht von selbst. Der Block endet mit Exit-Code 0, wenn alles gelaufen ist.
- **Blöcke mit SSH** (PowerShell 5.1 mit OpenSSH für Windows; Erfahrung aus M6-01): Per `Start-Process -WindowStyle Hidden` gestartete ssh-Tunnel lauschten nicht, und `ssh` ohne `-n` wartet nach dem Ende des Remote-Befehls auf die Konsole. Deshalb:
  - Tunnel von Hand starten, nicht aus dem Block;
  - `ssh` immer mit `-n`;
  - Ziel des Tunnels `127.0.0.1`;
  - kurze Timeouts (`-o ConnectTimeout=...`);
  - Fortschritt je Schritt ausgeben, damit ein Hänger sichtbar wird.
- **Keine Rückfrage im Block** (`Read-Host`): Der Block läuft ohne Eingabe.
- **Ausgaben, die Otto weitergibt**, enthalten keine Secrets, internen URLs, Kennungen oder exakten AOIs (`CLAUDE.md`, Unverrückbar).
- **Der Plan nennt den Aufruf** mit PR-Nummer und Namen, damit Otto ihn nur noch einfügt.

## Gesamtprobe

Die Gesamtprobe (M6-35, `docs/plans/m6/m6-35-lokale-gesamtprobe.md`) startet Oberfläche, `api` und Keycloak des
Branches zusammen unter `https://earthx.localhost` auf Ottos Rechner. Für sie gilt eine **dauerhafte Ausnahme** von
„kein `up`/`down`“ (F7 = 1, Otto 18.12.2026), eng begrenzt:

- **Nur** das Compose-Projekt `earthx-stack-probe`, seine Images `earthx-stack-probe-*` und der Ordner
  `..\earthx-ausgaben\probe-ca\` (Zertifikat und Wurzel der Probe). Bau, Start, `exec`, Schreiben in die Datenbank des
  Projekts, `down -v` und Entfernen der Images sind dort erlaubt; nirgends sonst.
- **Erweiterung (Otto 19.12.2026, M5-46 G7):** Zusätzlich Laden und Entfernen genau des Images
  `pgsty/silo@sha256:e4c99e238f95c277084ff4ea3d1767cda5cd53739d1405d86f5bb6cfa5022d8f` (per Digest wie im WAL-Test,
  `deploy/pgbackrest/compose.check.yaml`), nur als Dienst im Projekt `earthx-stack-probe`
  (`docs/plans/m5/m5-46-gateway-nachweis.md` §7).
- Alles läuft über `scripts/stack-probe.ps1` (`-Action ca`, `start`, `end`, `ca-remove`, optional `-Overlay <name>`).
  Der Block ruft nur das Skript auf; Compose-Befehle stehen nicht im Block, darum greift die Vorprüfung nicht.
- **Kopf jedes Blocks:** Er nennt die Ausnahme mit F7, Datum und diesem Abschnitt, das Projekt, die Images und den
  Ordner, und was der Block davon anfasst.
- Ports nur auf `127.0.0.1`: 443 (Proxy) und 18026 (Mailpit). Ist 443 belegt, bricht der Start vor allem anderen ab
  und nennt den Prozess.
- Keine Werte aus `.env`, keine Volumes oder Netze von Ottos Stack, keine Quelle; Secrets sind Wegwerfwerte in
  `$out\probe` und werden beim Ende gelöscht.
- Zertifikat: eigene Wurzel nur für `earthx.localhost` in `Cert:\CurrentUser\Root`, ihr Schlüssel wird nie
  gespeichert; das Zertifikat gilt 365 Tage, danach ersetzt `-Action ca` Wurzel und Zertifikat.
- **Erweitern:** Eine spätere Aufgabe (etwa M5-45) legt `deploy/probe/compose.<name>.yaml` an und ruft
  `stack-probe.ps1 -Action start -Overlay <name>` auf. Sie braucht keine neue Frage, solange sie in diesen Grenzen
  bleibt; ein anderes Projekt, andere Ports oder Pfade außerhalb von `$out` und `probe-ca` fragen neu.
- **Schritte eines Overlays** (M5-45, `docs/plans/m5/m5-45-keys-am-konto.md` §13.1): Liegt neben dem Overlay
  `deploy/probe/<name>/prepare.py`, führt der Start den Dienst `prepare-<name>` des Overlays vor `catalog-load` aus; liegt
  dort `check.py`, führt das Ende `check-<name>` mit den gesammelten Logs vor `down -v` aus. Beide Dienste tragen das
  Profil `setup`, laufen nur über das Skript und schreiben nur unter `$out\probe`; ihre Ausgabe nennt nur Zahlen.
- **Schritte für Browser-Schritte** (M5-46, `docs/plans/m5/m5-46-gateway-nachweis.md` §11): Liegt neben dem Overlay
  `deploy/probe/<name>/steps.psd1`, liest das Skript die Datei als Daten (`Import-PowerShellDataFile`, kein Code). Die
  Liste `start` läuft nach dem `up` des Starts; jede andere Liste ruft ein Block mit
  `stack-probe.ps1 -Action step -Step <liste>` im laufenden Projekt auf. Ein Eintrag ist ein Verb und ein Dienst des
  Overlays: `run` (ein Schritt mit Profil `setup`, einmal), `stop` oder `start` (ein Dienst des Projekts). Andere Verben
  oder Namen bricht das Skript ab. Seit M5-48 (`docs/plans/m5/m5-48-jobs-mit-key.md` §3) dazu `up` (ein Dienst des
  Overlays, bis er gesund ist), `exec <dienst> <datei>.py` (ein Skript aus dem Ordner des Overlays im laufenden Dienst)
  und `mounts <volume> <dienste>` (genau diese laufenden Dienste binden das Volume ein). Die Liste `images` nennt Ziele
  von `backend/Dockerfile`, die der Start als `earthx-stack-probe-<ziel>:local` baut, die Liste `logs` Dienste, deren
  Logs das Ende zusätzlich zu `api`, `auth` und `proxy` liest; beide sind keine Schritte.
- **Images per Digest:** Das Ende entfernt die Images, die ein Overlay nach einer Erweiterung von F7 per Digest lädt
  (`$PulledImages` im Skript, derzeit nur Silo), und zählt sie bei „nichts uebrig“ mit.
