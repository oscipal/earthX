# Freigaben der Anzeige

Je Harvest-Lauf mit Stapel eine Datei `<Tag>-<n>.yaml` (`adr/0039` §8.4, Plan `docs/plans/anzeige/a2-pruefschritt.md`
§6.4), geschrieben vom Schritt `harvest-display`: Zahl der Blöcke je Quelle, Fingerabdruck des Stapels (Eintrag und
Fassung, sortiert), Entscheidung nach `backend/catalog/display_rules.yaml` (`decided_by: rules`) oder `pending` mit
Grund, die Stichprobe mit dem Ergebnis ihrer tieferen Prüfung. Welche Einträge im Stapel stehen, steht in Postgres
(`earthx_display_check.batch`), nicht hier: keine Adresse, kein Titel.

`catalog-load` macht den Stapel einer Datei `approved` sichtbar, wenn ihr Fingerabdruck dem Stapel in Postgres gleicht.
Die erste Datei ist immer `pending` (Probelauf). Nur Otto setzt `rejected` oder `revoked_on: <Tag>`; mit `revoked_on`
warten alle Blöcke des Stapels wieder und kommen ohne neue Fassung nicht von selbst zurück; ebenso nach `rejected`. Eine
`pending`-Datei kann Otto von Hand freigeben (`decision: approved`, `decided_on`, `decided_by: otto`); ihre Blöcke
warten dafür `retry_days` aus `display_rules.yaml`, danach stapelt ein Lauf sie neu und die Datei passt nicht mehr.
