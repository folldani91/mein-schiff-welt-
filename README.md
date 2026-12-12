# Mein-Schiff-Welt – Datenaufbereitung

Baut die Regionspakete (`.dat`) für das iPad-Spiel **TUI Cruises Kapitän** auf einem kostenlosen GitHub-Rechner.

## Dateien
| Datei | Zweck |
| --- | --- |
| `build_region.py` | Lädt Kartendaten und baut ein Regionspaket |
| `pruefe_paket.py` | Prüft ein fertiges Paket |
| `regionen.json` | Grenzen und Kartenquellen aller 14 Regionen (inkl. Testregion Kieler Bucht) |
| `requirements.txt` | Python-Bibliotheken |
| `welt-bauen.yml.txt` | Inhalt der Steuerdatei `.github/workflows/welt-bauen.yml` |

## Ablauf
1. Reiter **Actions** → **Welt bauen** → **Run workflow** → Region wählen → starten.
2. Nach dem grünen Haken liegt das Paket unter **Releases**.
3. `.dat`-Datei in den Spielordner `regionen/` legen.

Zuerst immer `kieler_bucht` bauen. Bei einem roten Kreuz: Lauf antippen, Fehlermeldung als Screenshot an Claude schicken.

## Quellen und Lizenzen
- © OpenStreetMap-Mitwirkende, Lizenz ODbL (Küsten, Gebäude, Seezeichen)
- Copernicus DEM GLO-30, © DLR e.V. 2010–2014 und © Airbus Defence and Space GmbH 2014–2018, bereitgestellt unter COPERNICUS durch die EU und ESA
- GMRT Global Multi-Resolution Topography (enthält GEBCO-Daten)

Nur für das Spiel, nicht zur Navigation.
