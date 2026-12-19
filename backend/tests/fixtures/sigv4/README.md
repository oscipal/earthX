# Testvektoren der Signatur V4 (M5-46)

`aws4_testsuite/` ist ein Auszug aus der Testsammlung von AWS für die Signatur V4, so wie botocore sie mitführt
(`tests/unit/auth/aws4_testsuite/` im Repository `boto/botocore`, Zweig `develop`, geladen am 19.12.2026). Die Dateien
sind unverändert. Lizenz: Apache-2.0, siehe `LICENSE.txt` und `NOTICE` in diesem Verzeichnis.

Je Fall gibt es vier Dateien: `.req` (die Anfrage), `.creq` (der kanonische Request), `.sts` (der zu signierende Text)
und `.authz` (der Wert von `Authorization`). Die Sammlung signiert mit der Key-ID `AKIDEXAMPLE`, dem Secret
`wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY`, Region `us-east-1`, Dienst `service` und der Zeit `20150830T123600Z`;
das sind die öffentlichen Beispielwerte aus der Dokumentation von AWS, kein Key eines Kontos.

**Auswahl:** nur Fälle ohne Query und ohne Normalisierung des Pfads. Der Signierer von `gateway` signiert keine Anfrage
mit Query, und S3 normalisiert Pfade nicht (`docs/plans/m5/m5-46-gateway-nachweis.md` §3.2, G2). Geprüft werden
damit Kopfzeilen (Groß- und Kleinschreibung, Reihenfolge, doppelte Namen, Leerraum, Folgezeilen), Pfade mit UTF-8 und
den nicht reservierten Zeichen sowie der Hash eines Rumpfs.

Gebraucht von `backend/tests/earthx/gateway/test_sigv4.py`.
