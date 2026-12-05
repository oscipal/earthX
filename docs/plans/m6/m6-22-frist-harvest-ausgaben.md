# M6-22 — Frist für die Ausgaben des Harvest-Laufs

**Stand:** 05.12.2026, **Fassung 2 (gebaut).** Die Antworten Otto F1–F6 stehen in §2a; Fassung 1 (Rückfragen) ist der erste Commit im Draft-PR [#524](https://github.com/oscipal/earthX/pull/524). **Aufgabe:** M6-22 laut `docs/plans/m6/m6-server-und-konten.md` §6 (Zeile folgt mit dem Bau) und Befund E10 aus `docs/plans/m6/m6-14-datenschutz.md` §6 (D7 = 1). **Stufe B**, ein Draft-PR auf einem `claude/`-Branch.

**Grundlage:** `m6-14-datenschutz.md` (P22 „Ausgaben ohne Frist“, P23 „Postfach ohne Regel“, E10, D7); `m6-10-harvest-server.md` §3.2 (Ausgaben, „Aufräumen nach 30 Tagen als Vorschlag im Handbuch, nicht automatisch“), §4 (Sperren); `deploy/harvest-cycle.sh`; `deploy/systemd/earthx-harvest.{service,timer}`; `deploy/setup.sh` (Schritt 8 und 12); `deploy/monitoring/watch.sh`; `docs/betrieb.md` §7.4, §10.2 (N2), §11, §14; `docs/go-live.md`; `scripts/harvest-cycle.ps1` (nur gelesen).

**Belegstufen:** **P** im Repo gelesen, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Befund (P):** Unter `/var/lib/earthx/ausgaben/<Tag>_<HHmm>[-<n>]/` bleibt jeder Lauf für immer. Das Protokoll enthält die vollen Zeilen der Container (M6-10 §3.2), also Hosts und Pfade der Quellen, keine Daten von Nutzern. M6-14 will für jede Ablage eine Frist (E10). Der Wächter zählt den Platz, löscht aber nichts; `betrieb.md` §7.4 sagt „Frist setzt M6-10“, M6-10 hat sie auf einen Vorschlag im Handbuch verschoben.
2. **Vorschlag:** Ein eigenes kleines Skript `deploy/harvest-prune.sh` löscht Ordner im Namensmuster der Läufe, die älter als F1 Tage sind. Gegenstand der Frist ist nur das Verzeichnis der Ausgaben; GitHub (PR-Text, `docs/harvest/`) ist nicht betroffen.
3. **Das Postfach (P23)** ist nicht zu bauen, sondern im Handbuch zu regeln (Otto); ebenso Ottos lokaler Ordner `..\earthx-ausgaben\`, den `scripts/harvest-cycle.ps1` und `local-check.ps1` befüllen.

## 1. Entwurf (gilt nach den Antworten, Abweichungen je nach F1–F6)

- **Was gelöscht wird:** nur direkte Unterordner von `EARTHX_HARVEST_OUT` (Vorgabe `/var/lib/earthx/ausgaben`), deren Name genau `^[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{4}(-[0-9]+)?$` entspricht, die ein echtes Verzeichnis sind (kein Symlink, auch nicht der Wurzel), und deren Alter nach **dem Namen** (nicht nach der Änderungszeit) über der Frist liegt. `lauf.lock`, fremde Dateien und Ordner anderer Muster bleiben. Gelöscht wird mit `rm -rf --one-file-system` auf den Ordner selbst, nie über einen Link hinaus; ein Link innerhalb eines Ordners wird als Link entfernt, nicht verfolgt.
- **Nie während eines Laufs:** das Skript nimmt zuerst `lauf.lock` mit `flock -n` (wie der Lauf, also auch gegen einen Lauf von Hand) und dann die gemeinsame Sperre `/run/lock/earthx.lock` geteilt, wie Sicherung und Harvest. Belegt: nichts löschen, Exit 0, eine Zeile „übersprungen“; die nächste Runde holt nach.
- **Ausgabe:** nur Anzahl und Größe („3 Läufe gelöscht, 41 MiB; 62 bleiben“), nie ein Pfad oder Ordnername.
- **Tests** mit synthetischen Verzeichnissen in `tmp_path`: alt, neu, falsches Muster, Symlink (als Ordner und aus dem Ordner heraus), laufender Lauf (gehaltene Sperre), dazu Grenze der Frist, fehlende Wurzel, Wurzel als Symlink, Ausgabe ohne Namen, `shellcheck`.

## 2. Fragen an Otto

**F1 — Wie lang ist die Frist?** Ein Lauf ist für die Fehlersuche nach Tagen nützlich, nach Wochen kaum noch; der Bericht steht im PR.
1. 90 Tage **(Empfehlung, Vorschlag aus E10)**
2. 30 Tage (wie in M6-10 §3.2 als Vorschlag genannt)
3. andere Zahl: bitte nennen

**F2 — Bleibt der letzte erfolgreiche Lauf immer, auch über die Frist?** Fällt der Lauf lange aus, wäre sonst nach der Frist kein erfolgreicher Stand mehr da. Ein Lauf hinterlässt heute keine Marke für „erfolgreich“: `lauf-fehler.txt` zeigt nur den Fehler, ein abgebrochener Lauf hat weder das eine noch das andere.
1. Ja; ein Lauf schreibt am Ende, bei Exit 0, eine leere Datei `fertig` in seinen Ordner (kleine Änderung an `harvest-cycle.sh`, mit Test); der jüngste Ordner mit `fertig` bleibt immer **(Empfehlung)**
2. Ja, ohne neue Marke: der jüngste Ordner ohne `lauf-fehler.txt` und `herzschlag.txt` bleibt (ungenauer: ein abgebrochener Lauf zählt mit)
3. Nein; nach der Frist ist alles weg, auch bei Ausfall

**F3 — Wo läuft das Löschen?**
1. Eigener systemd-Timer (`earthx-harvest-prune.{service,timer}`, täglich um 03:15 UTC außerhalb der Läufe, `setup.sh` installiert), eigenes Skript; unabhängig davon, ob ein Lauf startet oder wegen leerer App-Schlüssel übersprungen wird **(Empfehlung)**
2. Am Ende des Harvest-Laufs in `harvest-cycle.sh` (hält `lauf.lock` ohnehin, weniger Teile; löscht aber nichts, wenn Läufe ausfallen, vor dem Go-Live oder bei leerem Schlüssel, und macht das große Skript noch größer)

**F4 — Ottos lokaler Ordner `..\earthx-ausgaben\` (Windows, neben dem Checkout):** Dort liegen die Läufe von `harvest-cycle.ps1` und die Prüfläufe `<pr>-<name>\` von `local-check.ps1`. Ich darf die Skripte nur lesen.
1. Nur Hinweis im Handbuch: gleiche Frist, von Hand oder per einzeiliger PowerShell-Zeile im Handbuch, die nur Ordner im Namensmuster `<Tag>_<HHmm>` und `<pr>-<name>` löscht; kein Skript im Repo **(Empfehlung)**
2. Regel als eigene Aufgabe im Skript `scripts/harvest-cycle.ps1` (eine Änderung an Ottos Doppelklick; bitte als neue Aufgabe, nicht in M6-22)
3. Gar nichts dazu im Handbuch

**F5 — Regel für das Postfach der Funktionsadresse (P23):** nur ein Text im Handbuch (`betrieb.md` §10.2 N2 / §11), den Otto umsetzt.
1. Mails von Betreibern und Nutzern nach 12 Monaten löschen, Mails mit Auskunfts- oder Löschwunsch nach Erledigung und Nachweis (ein Eintrag ohne Inhalt) nach 3 Jahren; Auflösung eines laufenden Streits hält die Frist an **(Empfehlung als Entwurf für den Anwalt, kein Rechtsrat)**
2. Frist von Ihnen: bitte nennen (Dauer, ob der Inhalt der Mails gelöscht wird oder nur das Postfach geleert wird)
3. Keine Regel; nur der Hinweis, dass es keine gibt (E10 bleibt offen)

**F6 — Meldet das Löschen etwas?**
1. Nur das Journal (`journalctl -t earthx-harvest-prune`), kein Herzschlag; ein Fehler macht die Unit `failed` und zeigt sich im Handbuch-Befehl `systemctl --failed`; der Wächter prüft keine Units **(Empfehlung, kein neuer Dienst bei healthchecks)**
2. Herzschlag `prune` wie bei Sicherung und Harvest (neuer Check in `healthchecks`, neues Secret, Änderung an `watch.sh`, `betrieb.md` §13)

## 2a. Antworten Otto (05.12.2026)

| Frage | Antwort |
|---|---|
| F1 | 90 Tage |
| F2 | 1: `fertig` bei Exit 0; der jüngste Lauf mit `fertig` bleibt immer, auch über der Frist; Läufe ohne `fertig` sind nach der Frist normal löschbar |
| F3 | 1: eigener Timer mit `deploy/harvest-prune.sh`, `Persistent=true` |
| F4 | 1: Hinweis plus PowerShell-Zeile im Handbuch, `scripts/` unverändert |
| F5 | 1 als Entwurf im Handbuch (12 Monate, Nachweis ohne Inhalt 3 Jahre), deutlich „Entwurf, prüft der Anwalt“; neue Frage an den Anwalt im M6-12-Plan (R25, Verweis P23) |
| F6 | 1: nur Journal |

Abweichungen vom Entwurf in §1, alle klein: Das Alter zählt in ganzen Tagen nach dem Namen; ein Ordner genau 90 Tage zurück bleibt, 91 Tage geht. Die gemeinsame Sperre wartet bis 10 min (nicht länger: ein Deploy oder Neustart hält sie selten lange, der nächste Tag holt nach). Ein Fehler beim Löschen (Exit 1) macht die Unit `failed`.

## 3. Gebaut

Alles wie hier aufgelistet, in einem PR.

`deploy/harvest-prune.sh` (neu); `deploy/systemd/earthx-harvest-prune.{service,timer}` (neu, bei F3 = 1); `deploy/setup.sh` Schritt 8 (Units); `deploy/harvest-cycle.sh` nur bei F2 = 1; `backend/tests/test_deploy_harvest_prune.py` (neu) und bei Bedarf `test_deploy_setup.py`; `docs/betrieb.md` §7.4, §11/§14 (Frist, Befehl von Hand, lokaler Ordner, Postfach); `docs/go-live.md` nur, wenn ein Schritt nötig wird (Timer läuft nach `setup.sh` von allein; vermutlich nur ein Prüfpunkt); M6-Plan §6 (Zeile M6-22); `docs/plans/m6/m6-14-datenschutz.md` §6 (Vermerk E10 gebaut); Zeile im `ENTSCHEIDUNGSLOG.md`. Nichts unter `frontend/`, `backend/earthx/`, `.github/`.

**Geprüft:** `backend/tests/test_deploy_harvest_prune.py` (neu), `test_deploy_harvest.py` (Marke `fertig`), `test_deploy_setup.py`, shellcheck 0.9.0.

**Prüfläufe:** kein `local-check`-Block: Das Skript braucht nur Bash und `flock`; die Tests laufen in der CI und hier.
