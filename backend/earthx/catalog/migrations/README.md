# Eigene Migrationen

Hier liegen die SQL-Migrationen, die EarthX **neben** pgstac braucht. pgstac bringt
sein eigenes Schema und seine eigene Migration mit (`pypgstac migrate`, in compose der
Dienst `pgstac-migrate`); was hier liegt, gehört uns.

**Was hier liegt:** `002_search_cache.sql` — der Anwendungs-Cache aus E4, angelegt in
**M1-06** für die föderierte Item-Suche. In M1-04 war das Verzeichnis leer, weil
Collections in pgstac liegen; die Nummerierung beginnt deshalb bei `002` (die `001`
war die Buchführungstabelle, bevor sie zum Läufer wanderte, siehe unten).

`006_jobs.sql` — die Warteschlange der Jobs aus M4-08a (`adr/0013` §5.1, §6.3):
`earthx_recipe`, `earthx_run`, `earthx_job` und die Zeile `earthx_job_limits` mit Deckel
und Grenze je Host. Die Tabellen gehören dem Modul `jobs`, das sie nur mit SQL
anfasst; sie liegen hier, weil `jobs` `catalog` nicht importieren darf und die
Buchführung des Läufers eine einzige sein soll. Jeder Fremdschlüssel ist
`RESTRICT` und hat einen Index.

`007_run_attachments.sql` — die Spalte `earthx_run.attachments` aus M4-11a: die
Begleitdateien eines Export-Jobs (`ATTRIBUTION.txt`, `citation.bib`, `aoi.geojson`), die
`api` baut und `jobs` ungelesen an den Lauf weitergibt.

`008_run_disk.sql` — die Spalte `earthx_run.disk_bytes` aus M4-11a: der geschätzte
Platzbedarf eines Laufs im Arbeitsordner, den der Aufseher vor dem Start prüft.

`010_job_scene_aoi.sql` — die Spalte `earthx_job.scene_aoi` aus M4-30: ob ein Auftrag ganze
Szenen ohne Fläche nannte, sein Rezept also die Vereinigung der Footprints als AOI trägt.
`aoi.geojson` im ZIP des Jobs sagt es; `api` findet es bei der Annahme, `jobs` speichert es ungelesen.

`011_job_aoi_provenance.sql` — die Spalte `earthx_job.aoi_provenance` aus M4-30: woher die Orts-AOI
eines Raster-Auftrags stammt (Attribution, Lizenz, Quelle). Je Job, nicht je Lauf, nicht im Rezept;
`jobs` speichert sie ungelesen, `api` schreibt sie ins ZIP des Jobs.

`012_permalink.sql` — die Tabelle `earthx_permalink` aus M4-19e: Auftrag und Ansicht hinter einer
zufälligen Kennung, die Frist fest 30 Tage ab Erstellung, dazu der SHA-256 des Löschschlüssels. Kein
Fremdschlüssel; `api` schreibt und liest über `jobs/permalinks.py`, der stündliche Aufräumer löscht.

`013_job_acquisition_years.sql` — die Spalten `earthx_job.acquired_first_year` und `acquired_last_year` aus
NM4-01: die Aufnahmejahre der Szenen eines Auftrags, aus denen die Attribution beim Abruf gebaut wird
(nie aus der Uhr). Je Job, nicht je Lauf, nicht im Rezept; `jobs` speichert sie ungelesen.

`014_bundle.sql` — die Tabelle `earthx_bundle` aus UI-01e: die `jobID`s hinter „Download all (ZIP)“ unter einer
zufälligen Kennung, die Frist das früheste Ende der Jobs, fest ab Erstellung. Keine AOI, kein Titel, keine Bytes;
`api` schreibt und liest über `jobs/bundles.py`, der stündliche Aufräumer löscht.

`016_dataset_search.sql` — die Tabelle `earthx_dataset_search` aus M5-22b: der Index der Datensatzsuche neben
pgstac, eine Zeile je Registry-Eintrag mit den vier Teilen des Suchtexts, einem `tsvector` in `simple`, `german` und
`english`, dem Text für Trigramme, der Box als vier Zahlen (kein PostGIS nötig) und der zeitlichen Ausdehnung. Legt
`unaccent` und `pg_trgm` an. `catalog-load` schreibt sie, `api` prüft sie beim Start.

`017_mosaic_selection.sql` — die Tabelle `earthx_mosaic_selection` aus M5-30b Teil 3 (`adr/0032` §10.2): die Auswahl hinter
einer Mosaik-Kachel-URL unter der ID, die der Hash ihres Inhalts ist (Datensatz, Assets, Item-IDs), dazu Reihenfolge, Umrisse
und Ausdehnung für die Kacheln. Frist 7 Tage, ein erneutes Anlegen verlängert sie; keine AOI. `api` schreibt und liest über
`catalog/mosaic_selection.py`, der stündliche Aufräumer von `jobs` löscht.

`018_overview.sql` — die Tabellen der Übersichtspyramide aus M5-30b Teil 8b (`adr/0032` §5.2, §5.3): `earthx_overview_request`
(„dieser Datensatz hat jetzt diese Fassung der Quelle“, geschrieben von `materialize` über `catalog`) und `earthx_overview` (eine
Zeile je Datensatz und Fassung: Status `building`/`ready`/`failed` mit Frist, Fehlerart, Hashes der Basiskacheln, `checked_at`,
`confirmed_at`; geschrieben von `jobs` nur mit SQL). Dazu die Funktion `earthx_overview_version` (die 16 Hexziffern der Fassung im
Objektschlüssel).

`019_overview_upkeep.sql` — die Tabelle `earthx_overview_upkeep` aus M5-38: eine Zeile je Pflegeaufgabe der Pyramiden (`extend`,
`sweep`) mit Zug-Nummer, Worker, Frist und frühestem nächsten Zug. Ein Worker nimmt den Zug, bevor er verlängert oder aufräumt;
die anderen lassen die Runde aus. Eine abgelaufene Frist wird übernommen. Geschrieben von `jobs` nur mit SQL.

`020_overview_omitted.sql` — die Tabelle `earthx_overview_omitted` (M5-30b, `adr/0032` Nachtrag 15.11.2026): je ausgelassener Basiskachel einer Pyramide eine Zeile (`x/y`, Fehlerart, Klasse, kurzer Grund ohne Adresse, Versuche, Zeit des letzten Versuchs). Eine Datei, die nach den Wiederholungen unlesbar bleibt, lässt nur ihre Basiskachel aus, die Pyramide wird `ready`, die stündliche Runde liest die Kachel erneut. Dazu erlaubt die Prüfung von `earthx_overview_upkeep.task` die Aufgabe `retry` und die Migration legt deren Zeile an (frei, `next_at` = jetzt); die Wiederholung nimmt Züge wie Verlängern und Aufräumen (019), ein Worker zugleich. Dazu die Tabelle `earthx_overview_host` (eine Zeile je Host der Quellen: `worker`, `lease_until`, `turn`): Die Wiederholung leiht sich die Hosts, von denen sie liest, für die Dauer des Lesens; `claim` lässt einen Host mit lebender Leihe in Ruhe, und `take_hosts` einen Host, von dem ein Bau liest, beides unter derselben Advisory-Sperre. Eine abgelaufene Leihe wird übernommen. Geschrieben von `jobs` nur mit SQL.

`021_listed_entry.sql` — die Tabellen gelisteter Einträge aus M5-40 (`adr/0033`, `docs/plans/m5/m5-40-gelistete-in-postgres.md`
§5.1): `earthx_listed_entry` (eine Zeile je gelistetem Eintrag mit Zustand, Herkunft je Eintrag und Grabstein, partielle
Indizes für Seiten nach Titel und die Filter Fläche, Zeit, Region und Kategorie, Schlüssel mit `COLLATE "C"`),
`earthx_region` und `earthx_region_part` (Grenzen aus `backend/catalog/regions.json`, in Stücke geschnitten). Geschrieben
von `catalog-load`, gelesen von `api` je Seite.

`022_source_host.sql` — Zeiger, Unterbrecher und Plätze je Host aus M5-37 (`docs/plans/m5/m5-37-zeiger-je-host.md`
§3): `earthx_source_host` (eine Zeile je Host: frühester Beginn der nächsten Anfrage, Fehler in Folge, Pausen) und
`earthx_source_lease` (ein Platz je laufender Anfrage, nummeriert bis zur Grenze, mit Frist und Herzschlag). Für
`materialize`, den Harvester und den Pyramidenbau über alle Instanzen; geschrieben je Anfrage auf einer eigenen
Verbindung im Autocommit. Die Regeln liegen als Funktionen `earthx_source_*` in derselben Datei (`CREATE OR REPLACE`),
damit `catalog` und `jobs`, die kein gemeinsames Modul importieren dürfen, dieselben aufrufen. Änderungen an diesen
Regeln kommen nur per neuer Migration (Otto, 16.11.2026).
Nachtrag Takt je Adresse (`docs/plans/querschnitt/takt-je-adresse.md` §3.5, F5 = 1): Eine Zeile beider Tabellen nennt
einen Host oder, als `addr:<adresse>`, eine Adresse, zu der Anfragen gruppierter Hosts verbinden; nie einen Datensatz
oder eine AOI. Der Kommentar „never … an address“ in der Migration gilt damit nicht mehr; die Migration selbst bleibt
unverändert (`test_migrations_stay_unchanged.py`), eine Migration nur für den Kommentar entfällt. Kein Hostname enthält
`:`, also kann kein Schlüssel einer Adresse einem Host gleichen. Der Schlüssel steht nie in einem Log, einer Ausgabe oder
einem Bericht.

`023_source_account.sql` — die Funktion `earthx_source_account` aus M5-37 PR 2: Ein Pyramidenbau nimmt vor jeder Datei
einen Zug; die Anfragen, die GDAL für die Datei stellte, verrechnet sie danach mit dem Zug des Hosts (wie
`gateway.HostPacer.account`), ohne bei null Anfragen etwas zurückzugeben.

`024_harvest.sql` bis `028_harvest_budget_rest.sql`, `030_harvest_keyset.sql` — der Harvest aus M5-19
(`docs/plans/m5/m5-19-harvest-kern.md`): Läufe mit Lauf-Sperre, Rohantwort und Zustand je Fund, Übergänge und
der Zustand je Quelle (024); die Version des Extraktors je Fund (025); weitere Abbruchgründe (026, 028); der offene
Durchgang über mehrere Läufe mit der Übernahme eines abgebrochenen Laufs (027); Seitenbudget, inkrementelle Durchgänge
und Sperrfrist nach `429` (028); Lesen nach Schlüssel statt Versatz, der Durchgang hält nur noch die zuletzt gelesene
id (030). Geschrieben von `discovery` über `earthx.catalog.harvest_store`.

`029_materialize_units.sql` — der Zustand einer Quelle je Einheit aus M5-58 (`adr/0038` §3.5,
`docs/plans/m5/m5-58-laufende-daten.md`): `earthx_materialize_group` (Validator je Listendokument) und
`earthx_materialize_unit` (Stand, Validatoren und Beiträge je Datei), dazu die Zähler je Einheit in
`earthx_materialize_runs`. Die Nummern 026–028 kamen aus M5-19 PR 2 (#379) später dazu.

`031_materialize_unit_expires.sql` — die Spalte `earthx_materialize_unit.expires` aus M5-58 PR 2: das `expires`
des Quell-Items einer Einheit, damit ein Neubau aus dem gespeicherten Zustand (`adr/0038` §3.4 Punkt 4) es ans Asset
schreiben kann. Nur zur Information.

`035_listed_search.sql` — die Spalte `earthx_dataset_search.entry` aus M5-42: volle und gelistete Einträge in einer
Suchtabelle (`adr/0026` §14 Punkt 1). Die Zeilen gelisteter Einträge schreibt `catalog-load` aus den veröffentlichten
Zeilen von `earthx_listed_entry`; sie haben keine Haltung der Items.

`036_listed_search_without_box.sql` — die Box einer gelisteten Zeile darf fehlen (M5-42): ein veröffentlichter
gelisteter Eintrag ohne Footprint (Ausdehnung nur über Regionen oder gar keine). Eine eigene Migration, weil 035 schon
angewandt sein kann.

`039_search_embedding.sql` — der Vektorarm der Suche aus M5-23 (`adr/0026` §14): die Erweiterung `vector`, die Spalten
`embedding halfvec(384)` und `embedding_model` und ein HNSW-Index. `catalog-load` schreibt die Vektoren nach dem
Hauptlauf in Stapeln; eine Zeile mit neuem Text verliert ihren Vektor bis dahin.

`040_health_check.sql` — der Health-Check je vollem Eintrag aus M5-24 (`adr/0025` §6.6): eine Zeile je Eintrag mit dem
letzten Check (bestanden oder rot mit Schritt und Grund, nie eine Adresse) und der Zeit des letzten Erfolgs. `api`
liefert sie unter `earthx:health` aus; das Prüfdatum steht so nie in der Registry.

`041_schedule_run.sql` — der Takt des `harvester` aus M5-24: je Aufgabe (`health`, `materialize:<dataset_id>`) der letzte
Start mit Ende und Ergebnis. Was fällig ist, folgt allein aus dieser Tabelle und der Uhr; ein Start ohne Ende gilt als
gescheitert.

`042_listed_display.sql` — der Anzeige-Block gelisteter Einträge aus `adr/0039` A1 (`docs/plans/anzeige/a1-stufe-anzeige.md`
§3): `earthx_listed_display`, eine Zeile je Eintrag mit Block (Art, geprüfte Adresse, Layer, Legende, Attribution, Fassung,
Anzeige-Stufe, Zustand mit Grund, Tag der Freigabe), Fremdschlüssel auf `earthx_listed_entry` mit `ON DELETE CASCADE`.
`catalog-load` setzt Stufe und Zustand aus Lizenzklasse und `paid_offer`; `api` liest sichtbare Blöcke ohne Adresse.

`043_display_check.sql` — die Prüfung des Wegs „Anzeige“ aus `adr/0039` A2 (`docs/plans/anzeige/a2-pruefschritt.md` §6.1):
`earthx_display_check`, je gelistetem Eintrag das letzte Ergebnis des Schritts `harvest-display` (bestanden, durchgefallen,
Notiz einer Abbruchregel, ohne Antwort) mit Profil, Host, Fassung, Versuchen, Stichprobe, Schutz, Stapel der
Freigabedatei und dem Stand von Lizenz und Herausgeber; wie `earthx_link_check`, nur Codes und Zahlen.

`044_display_import.sql` — die Vektor-Importe des Wegs „Anzeige“ aus `adr/0039` A4 (`docs/plans/anzeige/a4-vektor.md`
§3.2): `earthx_display_import`, je gelistetem Eintrag der Auftrag für die letzte Fassung seiner Quelle mit Zustand,
Lease, Ergebnis der eigenen Prüfung, Ausdehnung und Zoomstufen der Daten, Frist und Bestätigung. Die Naht zwischen
`discovery` (schreibt den Auftrag) und `jobs` (arbeitet ihn mit SQL ab), wie `earthx_overview_request`.

`045_display_robots.sql` — die gemerkten `robots.txt` des Wegs „Anzeige“ aus A3b F17
(`docs/plans/anzeige/a3b-stichprobe-uebersicht.md` §12): `earthx_display_robots`, je Host, dessen `robots.txt` eine Probe
oder die Kacheln eines Blocks verbot, der SHA-256 dieser `robots.txt` und wann sie gelesen wurde. Nur Host und Hash.

`046_display_search_extent.sql` — die Suchfläche eines Anzeige-Blocks aus `adr/0039` A12a
(`docs/plans/anzeige/a12-anzeige-in-der-suche.md` §2.6): die Spalte `search_extent` (Hülle des Fußabdrucks des Eintrags,
sonst die Ausdehnung der Quelle) und ein Teil-Index GiST darauf für die sichtbaren Blöcke. `catalog-load` schreibt die
Spalte im Schritt `display blocks`, nur wo sich der Wert ändert; die Suche nach Kartenbildern liest sie.

`047_display_search_area.sql` — die Suchfläche eines Anzeige-Blocks, mit der Region des Eintrags beschnitten (A12e,
`docs/plans/anzeige/a12-anzeige-in-der-suche.md` §10d): `search_area` (Fußabdruck bzw. Ausdehnung der Quelle, geschnitten
mit den Umrissen der Region; passt die Ausdehnung der Quelle nicht zur Region, die Region allein) und `search_note`
(`region_only` in diesem Fall). `search_extent` ist danach die Hülle von `search_area`. `catalog-load` schreibt beide im
Schritt `display blocks`, nur wo sich ein Wert ändert; der erste Lauf nach der Migration rechnet jeden Block neu.

`048_display_info.sql` — `GetFeatureInfo` eines WMS-Blocks (A13a, `docs/plans/anzeige/a13-wms-klick.md` §2.3):
`info_endpoint` (Adresse der Abfrage auf dem Host von `GetMap`), `info_layers` (`QUERY_LAYERS`), `info_format`
(`INFO_FORMAT`), `info_checked_at` (Tag der letzten Probeanfrage, auch für einen Dienst ohne Abfrage) und `info_state`
(`offered` nur nach bestandener Probeanfrage, sonst `failed`). Keine dieser Spalten gehört zur Fassung des Blocks; nichts
davon geht an den Browser.

`049_display_convert.sql` — die Raster-Aufträge des Wegs „Anzeige“ (A14a, `docs/plans/anzeige/a14-raster-dateien.md`
§5.3): `earthx_display_convert`, je gelistetem Eintrag der Auftrag für die letzte Fassung seiner Raster-Datei mit dem Weg
der Probe (`direct` oder `convert`), dem Format nach den ersten Bytes, der Größe laut `HEAD` (der Worker nimmt die
kleinsten zuerst, F13), Zustand, Lease, Ergebnis der eigenen Prüfung an Werten (auch der tieferen), Ausdehnung,
Zoomstufen, Frist und Bestätigung. Eine eigene Tabelle neben 044, weil deren Prüfungen bei `done` Vektor-Felder
verlangen; die Naht zwischen `discovery` und `jobs` wie dort.

`050_display_raster.sql` — was ein Raster-Block zeigt (A14a, Plan §5.3, §7.1): `earthx_display_raster`, je Raster-Block
Weg, Format (für die Marke der Suche, F9), Bänder, Datentyp, nodata, Skalierung, Einheit und der Standard-Look
(Farbtabelle, RGB, Klassen oder Graustufen mit Streckung), bei NetCDF Variable, gezeigter Schritt und Zahl der Schritte.
Geschrieben, wenn der Schritt einen bestandenen Auftrag in den Block übernimmt (A14a PR 2).

`051_identity.sql` — die Konten der Plattform (M6-17b PR 1, `docs/plans/m6/m6-17b-konten-backend.md` §3.2,
`adr/0043` §7.1, §7.3): eigenes Schema `identity` unter der eigenen Rolle `earthx_identity`, die außerhalb davon kein
Recht hat (A5). Konto (interne Kennung, `iss` und `sub` des IdP, Rolle, bestätigte Adresse), Sitzung (nur der Hash der
Kennung aus dem Cookie, Fristen, `auth_time`, `sid` des IdP), Login-Vorgang (10 min), Audit-Log (90 Tage), Löschliste
(nur Hashes) und die Buchung der Mails nach I15. Keine E-Mail, kein Name, keine IP. Die Rolle legt die Migration nur an,
wo sie fehlt; Anmeldung und Passwort gibt ihr `deploy/identity/db.sh` beim Release.

`055_boundary.sql` — die Grenzsätze der Statistik-Karte (A21a, `docs/plans/anzeige/a21-statistik-auf-der-karte.md`
§4.2): `earthx_boundary_set`, je Satz (Land und Ebene) und Stand die abgeleitete Kopie aus `backend/catalog/boundaries.yaml`
mit dem Zustand des Baus (`pending`, `built`, `failed`, Hash der gelesenen Datei, Zahlen), und `earthx_boundary_key`,
je gebautem Satz die Schlüssel mit Name, Fläche in km², Rahmen und Punkt für die Beschriftung. Keine Geometrie in
Postgres; Kacheln und `keys.json` liegen im Objektspeicher unter `reference/boundaries/`.

`056_account_terms.sql` — die Zustimmung zu den Nutzungsbedingungen (M6-18 PR 2, `docs/plans/m6/m6-18-login-frontend.md`
§2.7, `adr/0043` T4): je Konto die zuletzt angenommene Fassung und ihr Zeitpunkt, dazu das Ereignis `terms_accepted` im
Audit-Log. Geschrieben nur, solange `EARTHX_TERMS_VERSION` eine Fassung nennt.

`057_display_block_per_art.sql` — die Art eines Anzeige-Blocks und seiner Prüfung (A23, `adr/0039` §19,
`docs/plans/anzeige/a23-block-je-art.md`): die erzeugte Spalte `art` (`map`, `vector`, `raster`, später `table`, aus
`kind`) in `earthx_listed_display`, die Spalte `art` in `earthx_display_check` (für Altzeilen aus dem Block, sonst aus
dem Profil) und je ein eindeutiger Schlüssel `(dataset_id, art)` **neben** dem alten Schlüssel `dataset_id`; ein Trigger
füllt `art` einer Prüfung aus dem Profil, wo ein altes Image sie nicht schreibt. Nur additiv (Otto, 17.12.2026, F4 = 1):
alte Images laufen weiter, der Rückweg verliert nichts. Zwei Blöcke je Eintrag gibt es erst mit `058`.

`058_display_keys_per_art.sql` — die Schlüssel der Anzeige-Tabellen je Art (A23b, `adr/0039` §19.5,
`docs/plans/anzeige/a23-block-je-art.md` §6): `(dataset_id, art)` wird der Primärschlüssel von `earthx_listed_display` und
`earthx_display_check`, der alte Schlüssel `dataset_id`, der eindeutige Schlüssel aus 057 und der Trigger
`earthx_display_check_art` samt Funktion entfallen; `earthx_display_raster` bekommt die Spalte `art` (immer `raster`) und
den Fremdschlüssel `(dataset_id, art)` auf den Raster-Block (`NOT VALID`). Ein Eintrag kann je Art einen Block und eine
Prüfung haben. Kein Image von vor A23 darf mehr laufen (es schriebe mit `ON CONFLICT (dataset_id)` und fände keinen
Schlüssel; Otto baute alle Images nach dem Merge von A23 neu). Der Rückweg (von Hand, `psql -1 -f`, erst nachdem die Images auf den Stand von A23 zurück sind) behält je Eintrag einen
Block und eine Prüfung (F3, F5: der sichtbare Block, der kein WMS ist, die Daten vor dem Bild) und löscht den zweiten; er verliert deshalb Daten, die
die nächste Ernte neu baut.

`059_user_keys.sql` — die Keys der Nutzer am Konto (M5-45, `docs/plans/m5/m5-45-keys-am-konto.md` §2, `adr/0034` §5.2,
`adr/0043` §7.2): `identity.user_key` je Konto und Anbieter mit Art, Chiffrat (AES-256-GCM), Nonce, Salz, Fassung des
Instanzschlüssels, Status und Zeiten; `identity.key_attempt` zählt die Eingaben je Konto für die Grenzen (eine Stunde);
`identity.audit` bekommt die Spalte `provider` und die Ereignisse `key_stored`, `key_removed`, `key_rejected`. Kein Key,
kein Hash eines Keys, keine IP, kein User-Agent, keine AOI. Nur additiv.

`060_key_check_tried.sql` — die Spalte `identity.user_key.check_tried_at` (M5-46,
`docs/plans/m5/m5-46-gateway-nachweis.md` §5, G5 = 1): wann `api` einen Key zuletzt beim Anbieter geprüft hat, auch wenn
die Prüfung nicht durchkam. Ein gespeicherter Key wird höchstens einmal in 10 min geprüft; `api` nimmt sich die Prüfung
mit einem bedingten `UPDATE` dieser Spalte, sodass von mehreren Instanzen nur eine fragt. Nur additiv.

`061_table_import.sql` — die Tabellen-Blöcke der Statistik-Karte (A21c, `docs/plans/anzeige/a21-statistik-auf-der-karte.md`
§8.3, §17.4): `earthx_listed_display` kennt die Art `table` und nennt für sie Grenzsatz und Stand (`boundary_set`,
`boundary_stand`, Pflicht vor dem Zeigen). `earthx_table_import` hält je Eintrag den Auftrag für die Tabelle (Fassung,
Adresse, Host, Land der Quelle, Zustand mit Pacht wie 044, Ergebnis mit Format, Satz, Stand, Treffern, Rahmen, Zeit und
Speicher). Eine eigene Tabelle, weil `earthx_display_import` nur `dataset_id` als Schlüssel hat und ein Eintrag Vektor
und Tabelle haben kann. Additiv; der Rückweg löscht die Tabellen-Blöcke, weil die alte Prüfung von `kind` sie nicht kennt.

`062_display_import_types.sql` — die Spalte `earthx_display_import.types` (A24b, `docs/plans/anzeige/a24-typwahl-wfs.md`
§10.7, F12 = 1): bei einem Block aus allen Typen eines WFS je Typname die Beschriftung für die Spalte `earthx_type`
(Titel des Typs, sonst sein lokaler Name). Der Schritt schreibt sie mit dem Auftrag, der Worker liest sie beim Claim und
loggt sie nie. Nur additiv.

`063_display_import_mixed.sql` — die Geometrieart `mixed` in `earthx_display_import.geometry` (A24b PR 2,
`docs/plans/anzeige/a24-typwahl-wfs.md` §10.12, F13 = 1): Punkte, Linien und Flächen in einer Kachelebene, aus einem Block
aller Typen eines WFS oder aus einem einzelnen Dienst oder einer Datei. Additiv; die Migration läuft vor dem neuen Worker-Image,
denn dieses schreibt `mixed`. Der Rückweg löscht die Importe der Art `mixed`, weil die alte Prüfung sie nicht kennt; ihre
Kacheln und Stile im Objektspeicher bleiben liegen, ein älteres Frontend zeigt sie nicht an.

`064_display_convert_newer.sql` — die Spalten `earthx_display_convert.newer_version` und `newer_seen_at` (QS-6 Teil 2,
F-A14b-3, `docs/plans/anzeige/qs6-kopf-direkter-cogs.md` §4): die neue Fassung einer direkt gelesenen Raster-Datei, die der
Lauf innerhalb der 7 Tage seit dem letzten Auftrag fand. Solange sie gesetzt ist, ist der direkte Block verborgen
(`RASTER_READY`); der nächste Auftrag leert sie und fordert die neue Fassung an. Kopien nehmen sie nie. Additiv; die
Migration läuft vor dem Image, das die Spalten liest. Der Rückweg löscht die Spalten.

`065_key_confirmation.sql` — die Bestätigung eines Keys (M5-47, `docs/plans/m5/m5-47-kacheln-mit-key.md` §3.11, H22–H27):
an `identity.user_key` `rejections`, `rejected_since` und `unknown_since`, an `identity.audit` die Spalte `code`, nur bei
`key_rejected` und nur mit `InvalidAccessKeyId` oder `SignatureDoesNotMatch`. Ein unbestätigter Key steht als `unchecked`
ohne `checked_at`. Nur additiv.

`066_table_print.sql` — die Spalten `earthx_table_import.layout_print` und `recipe` (A28,
`docs/plans/anzeige/a28-leserezepte.md` §6, F4 = 1): der lesbare Abdruck des Layouts einer Tabelle, die mit einem
Layout-Code scheiterte, und das versuchte Rezept (`<name>@<revision>`). Der Export `a28-export` gruppiert danach,
`catalog-load` fordert die Importe eines Abdrucks mit Rezept neu an. Kein Wert des Rumpfs, keine Adresse. Additiv; der
Rückweg löscht die Spalten.

`067_keyed_runs.sql` — Läufe mit dem Key eines Nutzers (M5-48, `docs/plans/m5/m5-48-jobs-mit-key.md` §2.1, §2.9, §9a):
an `earthx_run` Anbieter und Konto des Keys, die Freigabe, die `api` bei der Annahme mit dem Instanzschlüssel
unterschreibt (HMAC über Konto, Anbieter und Frist), und die SHA-256 der beiden Tickets des laufenden Versuchs; an
`identity.audit` das Ereignis `key_used`. Kein Key, kein Ticket im Klartext. Additiv; der Rückweg löscht die Spalten
und die Zeilen von `key_used`.

`068_account_browser_tag.sql` — die Kennung eines Kontos für das, was seine Browser behalten (M6-39 PR 2,
`docs/plans/m6/m6-39-ebenen-nach-reload.md` §9a, Nachtrag 24.12.2026): `identity.account.browser_tag`, zufällig (32
Hex-Zeichen), weder Adresse noch `sub` noch `account_id`. `GET /account` liefert sie; die Seite verwirft eine gespeicherte
Liste mit anderer Kennung. Additiv mit Vorgabewert; der Rückweg löscht die Spalte.

`069_boundary_austria.sql` — die Grenzsätze Österreichs (A21f-AT PR 1, `docs/plans/anzeige/a21f-statistik-at-eu.md`
§7, §13): `earthx_boundary_set` nimmt das Land `AT` mit der Schlüsselform `gkz` und die Spalten `variant` (Wien ganz
oder in 23 Bezirken je Ebene) und `selection` (welche Flächen der Bau nimmt, vereinigt oder nach Präfix bildet); die
Regel von `set_id` nimmt die Variante auf. `earthx_boundary_key` nimmt `AT-<GKZ>` mit 1, 3 oder 5 Ziffern. Additiv bis
auf die erweiterten Prüfungen; der Rückweg löscht die Sätze AT und alle Varianten und setzt die Prüfungen von 055 zurück.

Die Buchführungstabelle `earthx_migrations` gehört nicht hierher, sondern dem Läufer
(`earthx/catalog/schema.py`) und wird von ihm angelegt. Sonst müsste jedes
Migrationsverzeichnis sie erneut mitbringen.

## Regeln

- Dateiname `<nnn>_<name>.sql`, dreistellig und fortlaufend: `002_search_cache.sql`.
- Eine angewandte Migration wird **nie** geändert. Der Läufer merkt sich eine
  Prüfsumme und verweigert den Dienst, wenn die Datei sich danach noch bewegt hat —
  eine nachträgliche Änderung ließe Datenbanken stillschweigend auseinanderlaufen.
  Stattdessen eine neue Datei schreiben.
- Datei und Buchungszeile laufen in einer Transaktion. Eine halb angewandte Migration
  kann deshalb nicht als erledigt gelten.
- **Rückwärts lauffähig** (ab 042; Otto, 29.11.2026, A1-Plan F3 = 1): Eine neue Migration ist additiv, sodass ein Image ohne sie auf
  dem neuen Schema läuft, und bringt unter `down/<nnn>_<name>.sql` ihren Rückweg mit. Der löscht, was sie anlegt,
  und ihre Buchungszeile, damit das nächste `catalog-load` sie wieder anwendet; von Hand in einer Transaktion
  (`psql -1 -f`). Der Läufer liest `down/` nie; ein Test fährt hin, zurück und wieder hin.
