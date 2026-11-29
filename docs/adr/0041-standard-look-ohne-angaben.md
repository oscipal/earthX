# ADR 0041 — Kachel ohne Darstellungsangaben zeigt den Standard-Look

- **Status:** **Angenommen** von Otto am 2026-11-29. Stufe A, Auftrag von Otto vom 28.11.2026 (Folge aus `docs/plans/m5/v3-allgemeine-pruefungen.md` §6). Zu Punkt 3: Die gemessenen Bänder ohne Angaben bleiben vorerst so; das Lesen über die Statistik kommt mit der API in M6.
- **Datum:** 2026-11-28.
- **Betroffen:** `backend/earthx/api/standard_look.py` (neu), `backend/earthx/api/tiler.py` (Verdrahtung der Kachel und ihres TileJSON), `adr/0001` Z4 (Wortlaut „Kachel-URL sagt alles“), `adr/0035`.

## Problem

Der Viewer schickt `rescale` und `colormap_name` mit jeder Kachel. Eine Anfrage nur mit `asset=…` (QGIS, TileJSON-Clients, später die API in M6) lieferte bei float32-Rastern (Höhenmodelle, MeteoSchweiz) ein ganz durchsichtiges Bild: Die Wandlung nach PNG streckt nicht, und die Maske wird leer. Bei Landbedeckung fehlten die Klassenfarben.

## Entscheidung

Nennt eine Kachel- oder TileJSON-Anfrage **keine** Darstellungsangabe (`rescale`, `colormap_name`, `colormap`, `color_formula`, `op`) und genau ein `asset`, nimmt der Tiler den Standard-Look der Registry:

1. Das Asset des Standardbilds (`default_render`) nimmt dessen Streckung (in den gespeicherten Zahlen, die die Kachel liest) und Farbtafel; bei `first_present` das Paar des erfragten Assets.
2. Jedes andere Band nimmt den Look der Collection (`look_of`), sofern er einen **festen** Bereich hat; der Bereich wird mit `band_scaling` aus der Einheit des Bands in die gespeicherten Zahlen zurückgerechnet.
3. Ein Band mit gemessenem Look (Streckung nach der Szene) bleibt, wie es war: Die Zahlen gäbe nur ein Lesen der Szene; der Viewer misst sie. Folge in M6 mit der API (Lesen über die Statistik mit Cache).

**Angaben der Anfrage haben immer Vorrang.** Nennt die Anfrage irgendeinen Teil eines Looks, wird nichts ergänzt: ein `rescale` allein bleibt grau, ein `colormap_name` allein behält seine bisherige Wirkung. Der Viewer ändert sich nicht. `resampling` gehört nicht zum Look und wird nicht ergänzt.

Das TileJSON gibt die Kachel-URL so weiter, wie angefragt; sie führt ohne Angaben zu derselben Kachel wie die mit den Standard-Angaben (Test je Eintrag).

## Folgen

- Die Kachel-URL ohne Look ist kein reiner Wert der URL mehr (`adr/0001` Z4, früherer Wortlaut des Tilers „ein Standard in der Registry ließe zwei Versionen dieselbe URL verschieden beantworten“): Ändert sich der Standard-Look eines Eintrags, ändert sich das Bild dieser URL. Die Viewer-URLs sind davon nicht betroffen, sie nennen den Look. Ein Cache vor dem Prozess, der Kacheln ohne Look hält, muss mit der Registry-Version ablaufen; heute gibt es keinen.
- Nur die Einzelszenen-Kachel und ihr TileJSON. Mosaik- und Übersichtskacheln sind nicht geändert.
