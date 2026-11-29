# Anzeige-Profile

Je Form eine Datei `<profil>.yaml` für den Weg „Anzeige“ (`adr/0039` §8.2, Plan `docs/plans/anzeige/a2-pruefschritt.md` §5):
`profile`, `way: display`, `kind` (Art des Anzeige-Blocks), `cost` (Reihenfolge der Warteschlange, §8.3), `per_run`
(Menge je Lauf), `probe_from` (die Aufgabe, die die Probe einhängt), `recognizes` (Format, Medientyp, `service=` der
Adresse, Endung, bei Kandidaten-Dateien das Format aus den ersten Bytes), `probe.max_bytes` und, wo nötig,
`proprietary` (erkannt, nie gezeigt: Abbruchregel 12). Ein Wert steht in höchstens einem Profil.

Gelesen von `earthx/catalog/display_profiles.py` im Prüfschritt `harvest-display` und in der Warteschlange. Ein Profil,
dessen Probe noch nicht eingehängt ist, erkennt und zählt nur.
