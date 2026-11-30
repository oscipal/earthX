# Onboarding-Profile

Je Art von Datensatz eine Vorlage `<profil>.yaml` für volle Einträge (`adr/0031` §7.1, V2): `profile`, `way`,
`derived_from`, `check_step` (der Operator von Checklistenpunkt 9, V3) und `fields` mit jedem Profil-Feld. Ein Eintrag
unter `../datasets/` schreibt trotzdem jedes Feld aus (KLAERUNGEN B10), nennt `profile:` und führt jede Abweichung mit
Grund unter `deviations:`.
`tests/catalog/test_profiles.py` hält jeden Eintrag gegen sein Profil; welches Feld wohin gehört, steht in
`earthx/catalog/profiles.py` (Plan `docs/plans/m5/v2-profile.md` §3).

Anzeige-Profile je Form aus `adr/0039` §8.2 liegen im Unterordner `display/` (eigene README, A2); jeder andere
Unterordner ist ein Fehler. Nichts hier kommt ins Image; der Prüfschritt `harvest-display` liest `display/` aus dem
Checkout.
