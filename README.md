# Quittly

Einfache Buchhaltung für Kleinunternehmer in Österreich (Fotografie, DJ, Handwerk …):
Einnahmen & Ausgaben, Rechnungen & Angebote, Aufträge, Fahrtenbuch mit Karte, Equipment,
E1a-/EÜR-Export und Bankimport – für Windows und macOS.

## Download

Die neueste Version gibt es unter **[Releases](../../releases/latest)**:

| System | Datei |
|---|---|
| Windows | `Quittly-Setup.exe` |
| Mac mit Apple-Chip (M1–M4) | `Quittly-Mac-AppleSilicon.dmg` |
| Mac mit Intel-Chip | `Quittly-Mac-Intel.dmg` |

Quittly sucht beim Start selbst nach Updates (abschaltbar unter Einstellungen → Versionen).

**Hinweise beim ersten Start:** Windows zeigt eventuell „Unbekannter Herausgeber“ → *Weitere Informationen → Trotzdem ausführen*.
Am Mac die App beim ersten Mal per Rechtsklick → *Öffnen* starten.

## Daten

Alle Daten (Rechnungen, Belege, Sicherungen) liegen lokal auf deinem Rechner – nichts davon ist in diesem Repository.

## Selbst bauen

- Windows: `build.bat` · Mac: `bash build_mac.sh`
- Neue Version veröffentlichen: Versionsnummer in `app/core.py` erhöhen und auf `main` hochladen → GitHub baut automatisch und legt ein Release an.
