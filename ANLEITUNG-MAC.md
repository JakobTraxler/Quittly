# Quittly auf dem Mac

Ein Mac-Programm kann nur **auf einem Mac** gebaut werden (Windows kann das nicht).
Der Bau dauert einmalig ca. 5 Minuten und ist automatisiert.

## Variante A – auf einem Mac bauen (empfohlen)

1. Python installieren: https://www.python.org/downloads/macos/ → „macOS 64-bit universal2 installer“ (3.12 oder 3.13).
2. Die Datei **Quittly-Mac-Quellcode.zip** auf den Mac kopieren und doppelklicken (entpackt sich).
3. Programm **Terminal** öffnen (Spotlight: ⌘ + Leertaste → „Terminal“), dann eintippen:
   `cd ` (mit Leerzeichen), den entpackten Ordner ins Terminal-Fenster ziehen, Enter.
   Danach: `bash build_mac.sh` und Enter.
4. Am Ende öffnet sich der Ordner `dist` mit
   - **Quittly.app** – in den Programme-Ordner ziehen,
   - **Quittly-Mac.dmg** – zum Weitergeben an andere Mac-Nutzer.

Gebaut wird für den Prozessor des Macs, auf dem gebaut wird (Apple Silicon M1–M4 oder Intel).

## Variante B – ohne Mac über GitHub (kostenlos)

1. Kostenloses Konto auf github.com anlegen, neues **privates** Repository erstellen.
2. Den Inhalt von Quittly-Mac-Quellcode.zip hochladen (inkl. Ordner `.github`).
3. Reiter **Actions** → „Quittly für macOS bauen“ → **Run workflow**.
4. Nach ca. 10 Minuten unter „Artifacts“: `Quittly-Mac-AppleSilicon` und `Quittly-Mac-Intel` (je eine .dmg).

## Erster Start auf dem Mac

Quittly ist nicht bei Apple registriert (kostet 99 $/Jahr). Beim ersten Öffnen daher:
**Rechtsklick auf Quittly → „Öffnen“ → „Öffnen“.** Danach startet es normal.
Falls macOS trotzdem blockiert: Systemeinstellungen → Datenschutz & Sicherheit → „Dennoch öffnen“.

## Unterschiede zu Windows

- Daten liegen in `Dokumente/Fotografie-Buchhaltung`, Einstellungen in `~/Library/Application Support/Quittly`.
- „Per E-Mail senden“ öffnet einen Entwurf in **Apple Mail** mit PDF im Anhang
  (beim ersten Mal fragt macOS, ob Quittly Mail steuern darf → „OK“).
- Sicherungen (ZIP) sind zwischen Windows und Mac austauschbar – so kannst du deine Daten mitnehmen.
