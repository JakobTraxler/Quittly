# Quittly

Einfache Buchhaltung für Kleinunternehmer in Österreich: Einnahmen, Ausgaben, Bankkonto, Rechnungen/Angebote,
Mahnungen, Equipment (AfA), Fahrtenbuch, Jahresabschluss.

## An jemanden weitergeben (z. B. Kollegen)

1. `build.bat` doppelklicken (einmalig, braucht Python). Dauert ein paar Minuten.
2. Ergebnis: `dist\Quittly-Windows.zip` – diese Datei verschicken.
3. Empfänger: ZIP entpacken (z. B. nach `C:\Programme\Quittly` oder `Dokumente`), `Quittly.exe` starten.
   Python wird **nicht** gebraucht. Beim ersten Start fragt das Programm Name, Adresse, Bankdaten und Logo ab.
4. Windows zeigt beim ersten Start evtl. „Der Computer wurde durch Windows geschützt“ (das Programm ist nicht
   kostenpflichtig signiert) → „Weitere Informationen“ → „Trotzdem ausführen“.

**Im ZIP sind keine Daten von dir:** Rechnungen, Belege, Kontakte, Logo und Einstellungen liegen in deinem Datenordner
(`Dokumente\Fotografie-Buchhaltung` bzw. bei Neuinstallationen `Dokumente\Quittly`) – nicht im Programmordner.

**Eigenes EXE-Symbol:** `app\assets\icon.ico` vor dem Bauen durch eine eigene .ico-Datei ersetzen.

## Mac

Gleicher Programmcode. Auf einem Mac Python 3.13 (python.org) installieren und im Terminal `bash build_mac.sh`
ausführen → `dist/Quittly.app`. Beim ersten Öffnen: Rechtsklick → „Öffnen“ (nicht signiert).

## Neu in Version 0.15.2

- Automatische Updates: Quittly sucht beim Start (einmal am Tag) nach einer neuen Version und installiert sie auf Wunsch mit einem Klick
- Einstellungen → Versionen: „Jetzt nach Updates suchen“, automatische Suche ein/aus, Versionen überspringen (und wieder anbieten)
- Neue Versionen werden automatisch auf GitHub gebaut (Windows-Installer, Mac für Apple-Chip und Intel) – kein eigenes Bauen mehr nötig

Downloads und alle Versionen: https://github.com/JakobTraxler/Quittly/releases

## Neu in Version 0.15.1

- Eine Zahlung für mehrere Rechnungen: Buchungen → Mehr ▾ → „🧾 Rechnungen zuordnen …“ – Betrag verteilen, auch Teilzahlungen; die Buchung bleibt eine Buchung wie am Kontoauszug
- Rechnung auf „Bezahlt“: neuer Knopf „Sammelzahlung / Teilzahlung …“; Rechnungsliste zeigt „teilw. – offen …“, Mahnungen ziehen Bezahltes ab
- Bankimport/Abgleich erkennt Sammelzahlungen (mehrere Rechnungsnummern im Verwendungszweck oder passende Summe beim selben Kunden)
- Kontakt löschen, der noch verwendet wird: auf anderen Kontakt übertragen (Duplikate zusammenführen, fehlende Angaben übernehmen) oder ohne Kontakt lassen (Buchungen werden markiert, Hinweis in der Übersicht)
- Neuer Einstellungs-Reiter „Tastenkürzel“: alle Kürzel beschrieben und frei änderbar (Strg+N neu, Strg+F suchen, Strg+K überall suchen, Entf löschen, Strg+1…9 Bereiche, Strg+S speichern …)
- Überall suchen (Strg+K): Kunden, Aufträge, Rechnungen und Buchungen in einem Suchfeld – Enter öffnet
- Beleg (PDF/Foto) einfach auf eine Buchungszeile ziehen – wird angehängt
- Schneller: Buchungsliste baut sich bei vielen Buchungen ein Vielfaches schneller auf (Kategorie-Auswahl erst beim Anklicken), Programmstart 1–2 s schneller (Karte lädt erst bei Bedarf), Zahlungsvorschläge werden zwischengespeichert, Datenbank-Indizes

## Neu in Version 0.15

- 🗺 Karte beim Kunden: Knopf neben der Adresse – Pin auf der Karte, Entfernung und Fahrzeit von deiner Startadresse, „+ Fahrt anlegen“ und „In Google Maps öffnen“
- 🗺 Karte im Auftrag neben „Ort“ (ohne Ort: Kundenadresse); „+ Fahrt anlegen“ verknüpft die Fahrt gleich mit dem Auftrag
- Karten laden nur auf Knopfdruck und haben jetzt abgerundete Ecken
- Auftrag: Häkchen „= Kundenadresse“ beim Ort – übernimmt die Adresse des Kunden automatisch
- Location & Technik: Fotos der Location (hineinziehen, Doppelklick öffnet groß), optional in der Auftragsmappe
- Galerie-Link mit Passwort (sichtbar), „Kopieren“ und „✉ An Kunden …“ mit fertigem E-Mail-Text
- Umbenennen: im Reiter „Verknüpft“ (Rechtsklick oder F2) – Ordner, Dateien, Rechnungs-Betreff, Buchung, Fahrt – und Aufträge per Rechtsklick in der Liste
- Gespeicherter Auftrag nicht in der Liste (z. B. Status „Fertig“ unter „Aktive Aufträge“)? Quittly sagt jetzt warum und springt auf Wunsch hin
- Sortieren nach Zahlen und Beträgen in allen Tabellen richtig (11 vor 100, 1.234,56 € nach Wert, Datum chronologisch)
- Fahrtenbuch: Adresssuche zuerst in Österreich, Knopf „Kundenadresse“, Warnung bei ungewöhnlich weiten Routen, Kartenkacheln über Quittly (mit Zwischenspeicher)
- Mac: App-Icon im Dock nach Apple-Vorgabe (nicht mehr größer als andere Programme)

## Neu in Version 0.14

- Fahrtenbuch mit Karte: Adresse A und B eingeben → „Route berechnen“ zeigt die Strecke auf einer modernen Karte und übernimmt die km (OpenStreetMap, kein Account nötig); km bleiben immer von Hand änderbar
- Aufträge: ein gemeinsamer Reiter „Verknüpft“ – Ordner, Angebote & Rechnungen, Einnahmen & Ausgaben und Fahrten in einem Baum, rechts mit Vorschau
- Vorschau von Rechnungen und Angeboten (auch Entwürfe) und von Belegen direkt im Auftrag
- Auswertung jetzt kompakt neben den Notizen (eigener Reiter entfällt)
- 📄 Auftragsmappe: alle Infos zum Auftrag als ein PDF – Bereiche per Häkchen wählbar (wird gemerkt), danach öffnen, per E-Mail senden oder teilen (WhatsApp, Smartphone-Link …)
- Rechnungen aus Aufträgen werden vorbefüllt: offene Fahrten, Mietmaterial (mit Aufschlag) und Verlängerung – abschaltbar unter Einstellungen → Rechnungen & Texte
- Rechnung: „+ Aus Fahrtenbuch“ übernimmt Fahrten als Position (km-Satz für Kunden einstellbar); Fahrten werden als „verrechnet“ markiert
- Optik: Beschriftungen stoßen nicht mehr an Eingabefelder; breitere Spalten bei Kategorien und Regeln

**Hinweis Karte:** Braucht Internet. Findet die Adresse nichts, genauer eingeben (Straße, PLZ, Ort) oder die km einfach selbst eintragen. Der Installer ist durch die Karte etwas größer.

## Neu in Version 0.13
- **Equipment als Ordnerbaum** (wie bei E-Mails, mit Unterordnern): Geräte per Drag & Drop in Ordner ziehen,
  Ordner ineinander ziehen. Rechtsklick: neuer (Unter-)Ordner, umbenennen, löschen, verschieben.
- Auswahllisten: „Vorschläge ▾“ für jede Branche.
- build.bat baut jetzt außerhalb von OneDrive (dort scheiterte die Installation der Pakete).

## Neu in Version 0.12
- **Export (links unten → Exportieren & Abschluss):** Einnahmen-Ausgaben-Rechnung mit frei wählbarem Zeitraum,
  E1a-Ausfüllhilfe für FinanzOnline und ein ZIP-Paket für die Steuerberatung.
- **QR-Code zum Bezahlen** auf Rechnungen: Rechnungen → Vorlagen → Häkchen „QR-Code zum Bezahlen“.
- **Belegerkennung:** Beim Anhängen eines PDF-Belegs werden Betrag, Datum und Händler vorgeschlagen.
- **Wiederkehrend:** Buchungen → Mehr ▾ bzw. Rechnungen → „🔁 Wiederkehrende …“.
- **Equipment-Gruppen**, Person/Organisation bei Kontakten, Rechtsform, eindeutige Kundennummern.
- **Tabellen:** Rechtsklick auf eine Spaltenüberschrift → Standard-Sortierung, Spalten ein-/ausblenden.
- **Menü-Symbole** änderbar unter Einstellungen → Aussehen (aufs Symbol klicken).
- Hinweis: Für den QR-Code wird beim Bauen das kleine Paket „segno“ mitinstalliert (passiert automatisch).

## Neu in Version 0.11 – für jede Branche (auch DJs)
- **„Anpassen …“** unten in den Dropdowns (Auftragsart, Einheiten) – Einträge hinzufügen, umbenennen, sortieren.
- **Branche** (Einstellungen → Firma bzw. beim ersten Start): Fotograf, DJ, Videograf, Sonstiges.
- **Packlisten-Vorlagen** im Auftrag → Packliste → „Vorlage ▾“.
- **Ablauf & Wünsche:** Ablaufplan mit Uhrzeiten (auch als PDF), Kundenwünsche, Fragebogen per E-Mail.
- **Location & Technik:** Strom, Zufahrt, Lautstärke, Sperrstunde, Verleihliste.
- **Zeiten & Verlängerung:** Aufbau/Beginn/Ende/Abbau, Verlängerungsstunden → „Auf Rechnung“.
- **Anzahlungs- und Schlussrechnung:** Auftrag → „+ Rechnung ▾“. Die Schlussrechnung zieht fertige
  Anzahlungsrechnungen automatisch ab.
- **Vertrag / AGB:** Einstellungen → Rechnungen & Texte – wird ans Angebot angehängt.
- **Versionsverlauf:** Einstellungen → Versionen.

## Neu in Version 0.10 – aufgeräumter Aufbau
- **Menü in Gruppen:** Arbeit (Übersicht, Aufträge, Rechnungen, Kontakte, Produkte) · Buchhaltung (Buchungen,
  Fahrtenbuch, Equipment) · Ablage (Dokumente).
- **Ein Reiter „Buchungen“** statt „Bankkonto & Kassa“ und „Einnahmen & Ausgaben“: oben Einnahmen, Ausgaben, Gewinn
  und „Noch zuordnen“, darunter Filter (Alle, Einnahmen, Ausgaben, Bank, Bar, Noch zuordnen, Ohne Beleg).
- **Ein Knopf „Importieren …“** (links unten) für alles: Datei hineinziehen – Kontoumsätze, Rechnungs-PDFs, Excel
  oder sevdesk-ZIP werden automatisch erkannt.
- **Einheitliche Fenster:** Buchung, Rechnung und Auftrag haben denselben Kopf (Titel, Kunde, Status) und unten
  rechts immer „Abbrechen“ und „Speichern“. Moderne Reiter in der Farbe des Bereichs.
- **Auftrag → „Verknüpfte Ordner“:** Ordner ausklappen, Unterordner anlegen, Dateien mit Vorschau ansehen.
  In der Auftragsliste öffnet ein Klick aufs Ordnersymbol den Ordner direkt.
- **Einstellungen:** Rechnungs-, Mahnungs- und E-Mail-Texte auf einer Seite („Rechnungen & Texte“), Kategorien,
  Regeln, Bank und Fahrtenbuch unter „Buchhaltung“.

## Neu in Version 0.9
- **Entwürfe:** Rechnungen und Angebote „Als Entwurf speichern“ – erst „Fertigstellen & senden“ vergibt die
  Nummer und sperrt das Dokument. Entwürfe sind im Reiter Aufträge als eigener Chip sichtbar.
- **Vorlagen mit Farbschema:** Farbfelder, „Wie Programm“, „Aus Logo“ oder eigene Farbe.
- **Dunkelmodus:** Einstellungen → Aussehen → Hell / Dunkel / Wie System.
- **Dokumente:** Belege und Rechnungen sind jetzt auch dort zu sehen – mit Vorschau, Infos zur Buchung und
  „Zur Buchung“. Diese Bereiche sind geschützt: Umbenennen geht (Verknüpfung bleibt), Löschen/Verschieben nicht.
  „⚠ ohne Buchung“ zeigt Belege, die zu keiner Buchung mehr gehören.
- **Umstieg von sevdesk:** Beim ersten Start „Von sevdesk umsteigen …“ oder später unter Einstellungen →
  Sicherung & Import. In sevdesk: Buchhaltung → Export → DATEV, ganzes Jahr, „Buchungsstapel und Belegbilder“ –
  die ZIP-Datei einfach auswählen. Übernommen werden Kontakte, Rechnungen (mit PDF, bezahlt-Status),
  Einnahmen/Ausgaben aus den Zahlungen und die Belege. Abschreibungen rechnet Quittly selbst; doppelte Einträge
  werden erkannt.

## Neu in Version 0.5

- **Bankkonto & Kassa ist die Zentrale:** Jede Einnahme/Ausgabe wird dort als Transaktion angelegt (Bank oder Bar).
  Einnahmen und Ausgaben sind Ansichten davon.
- **Dokumente:** eigene Ablage mit Ordnern/Unterordnern (z. B. SVS → Rechnungen), Hochladen per Drag & Drop,
  PDF-/Bildvorschau, Suche, Papierkorb. Wird mitgesichert.
- **Storno-Kategorien:** Rückzahlung an Kunden mindert die Einnahmen, Gutschrift vom Lieferanten mindert die Ausgaben.
- **Stornorechnungen** werden erkannt und mit der Rückzahlung im Bankkonto abgeglichen.
- **Rechnungsimport** auch für fremde Layouts (Nummer/Datum/Betrag), Betrag in der Prüftabelle änderbar,
  klare Meldung, wenn etwas nicht importiert wird.
- **Logo/Icon:** werden robust eingelesen, durchsichtige bzw. weiße Ränder automatisch abgeschnitten.
- **Sicherung komplett:** auch Dokumente, Jahresabschlüsse, Logo und Icon. Neuer PC: Quittly starten →
  „Ich habe eine Sicherung – wiederherstellen …“ → Backup-Ordner wählen → alles ist wieder da.

## Neu in Version 0.4

- Neuer Name **Quittly**; Name, Firmenname, Logo und Programm-Icon unter Einstellungen → „Firma & Aussehen“.
- **Kategorie-Regeln** (z. B. „ADOBE“ → Abos) – automatisch beim Import; Bankkonto → „⚡ Regel aus Auswahl“.
- **Mahnungen**: Glocken-Symbol bei offenen Rechnungen → Zahlungserinnerung, 1. und 2. Mahnung im Rechnungslayout.
- **Fahrtenbuch** mit Kilometergeld (0,50 €/km) – zählt automatisch als Ausgabe (KZ 9160).
- **Jahresabschluss** (Seitenleiste): Checkliste + Archiv mit E1a-Übersicht, Anlagenverzeichnis, Fahrtenbuch,
  Excel, Belege-ZIP und Datenbank-Kopie.
- Rechnungsliste: Symbole mit Hover-Text statt Text-Buttons.
- Ersteinrichtung für neue Nutzer, keine persönlichen Daten mehr im Programm.

## Starten (einmalig einrichten)

1. **Python installieren** (falls noch nicht vorhanden): python.org → Downloads → Python 3.13.
   Beim Installieren unbedingt **„Add python.exe to PATH“** anhaken.
2. **`start.bat` doppelklicken.** Beim ersten Mal wird die Programmumgebung eingerichtet (1–2 Minuten),
   danach startet das Programm direkt.

### Optional: echte .exe bauen
`build.bat` doppelklicken. Danach liegt das Programm in `dist\FotoBuchhaltung\FotoBuchhaltung.exe`.
Verknüpfung auf den Desktop ziehen – fertig. (Python wird dann zum Starten nicht mehr gebraucht.)

## Wo liegen meine Daten?

| Was | Standard-Ort | Ändern |
|---|---|---|
| Daten (Datenbank, Belege, Rechnungs-PDFs) | `Dokumente\Fotografie-Buchhaltung` | Einstellungen |
| Sicherungen | `Dokumente\Fotografie-Buchhaltung-Backup` | Einstellungen (Tipp: OneDrive) |

Im Datenordner sind alle Belege und Rechnungen ganz normal im Explorer sichtbar
(`Belege\2026\…`, `Rechnungen\2026\RE-20261001.pdf`).

## Aussehen

- Einstellungen → Aussehen: Farbschema (Orange, Blau, Grün, Petrol, Violett, Rot, Pink, Bernstein,
  Graphit oder eigene Farbe). Gilt nach einem Neustart für das ganze Programm.

## Sicherung

- Sofort sichern: Disketten-Symbol oben links neben „Quittly“ oder **Strg+S**.
- Jede Sicherung ist **eine ZIP-Datei mit allem** (Datenbank, Belege, Rechnungen, Dokumente, Logo):
  `Quittly_2026-12-15.zip`. Damit läuft Quittly auf einem neuen PC wieder wie vorher.
- Gesichert wird beim Schließen bzw. Herunterfahren (wenn sich etwas geändert hat) und beim Start,
  falls heute noch keine Sicherung gemacht wurde. Ein leerer Datenbestand wird nie automatisch gesichert. Dazu der Knopf „Jetzt sichern“ in den Einstellungen.
- Aufbewahrt: die letzten 3 Sicherungen + in Jahresordnern (`2026\`) eine pro Monat für 12 Monate.
- Wiederherstellen: Einstellungen → „Wiederherstellen …“ → Stand wählen oder „Andere ZIP-Datei …“
  (z. B. vom USB-Stick). Der aktuelle Stand wird vorher in `vor-wiederherstellung\` abgelegt.
- Neuer PC: Quittly installieren, beim ersten Start „Ich habe eine Sicherung …“ → ZIP-Datei wählen.
- Datenordner ändern (Einstellungen → Sicherung): Quittly bietet an, alle Daten in den neuen Ordner
  zu kopieren, und startet danach neu. Der alte Ordner bleibt als Kopie liegen.

## Aufträge

- Reiter „Aufträge“: ein Auftrag = ein Shooting/Gig mit Kunde, Termin, Ort, Status, Liefertermin,
  Galerie-Link, Notizen und Packliste.
- Foto-Ordner verknüpfen (z. B. RAW / Bearbeitet / Geliefert) – Quittly merkt sich nur den Pfad,
  die Fotos sind NICHT Teil der Sicherung.
- Angebote, Rechnungen, Einnahmen/Ausgaben und Fahrten verknüpfen → Auswertung (Gewinn pro Auftrag).
- „Angebot erstellen“ / „Rechnung erstellen“ direkt aus dem Auftrag (Rechnung übernimmt die Positionen
  aus dem Angebot), Kalendereintrag (.ics).
- Status frei anpassbar: Aufträge → „Status anpassen …“ (Name, Farbe, Reihenfolge, Bedeutung).

## Rechnungen

- 6 Gestaltungen: Klassisch (wie sevdesk), Modern, Minimal, Elegant, Kräftig, Kompakt –
  Rechnungen → „🎨 Vorlagen …“ → „Gestaltung“. Farbe pro Vorlage frei wählbar.

- Layout wie bisher in sevdesk (Logo, Schrift Jost, Fußzeile mit Bankdaten).
- Nummern: `RE-<Jahr><Nummer>`, z. B. RE-20261001. Startnummer in den Einstellungen so setzen,
  dass sie lückenlos an die letzte sevdesk-Rechnung anschließt.
- Entwurf = frei bearbeitbar. Beim ersten Statuswechsel wird nummeriert, das PDF gespeichert
  und die Rechnung festgeschrieben (danach nur noch stornieren).
- Status „Bezahlt“ legt automatisch die Einnahme im Jahr des Zahlungseingangs an.

## Neu in Version 0.3

- **Neues Design** mit Seitenleiste; Einnahmen grün, Ausgaben rot, Bankkonto blau, Equipment violett.
- **Zahlungsabgleich:** Rechnungen werden mit dem passenden Bankumsatz verknüpft – keine doppelten Einnahmen
  mehr, das Bezahlt-Datum kommt aus der Bank. (Rechnungen → „Zahlungen abgleichen“, läuft auch nach jedem Import.)
- **Equipment:** Kategorie „Equipment“ wählen → erscheint im Reiter Equipment. Bis 1.000 € sofort abgesetzt (GWG),
  darüber automatische AfA mit Halbjahresregel.
- **Listen:** nach jeder Spalte sortierbar, Strg/Umschalt für Mehrfachauswahl, Kategorie direkt per Dropdown,
  Doppelklick auf 📎 öffnet den Beleg.
- **Bank-Import:** Vorschau mit Häkchen – schon vorhandene Umsätze und 0-€-Infozeilen werden nicht angehakt.
- **Vorlagen** für Rechnungen/Angebote mit Live-Vorschau (Rechnungen → „🎨 Vorlagen …“).
- **Korrigieren:** festgeschriebene Rechnung → Storno + bearbeitbare Kopie.
- Neue Kategorien „Abos“ und „Privat / nicht betrieblich“ (zählt nicht zum Gewinn).
- Rechnungs-PDF: Spalten passen sich großen Beträgen an, USt-ID in der Fußzeile.

## Neu in Version 0.2

- **Rechnungen/Angebote:** Live-Vorschau im Fenster, Preisart pro Position (Pauschal, Stk, Std, Tag, km …),
  „PDF exportieren“ und „Per E-Mail senden“ (öffnet einen fertigen Mail-Entwurf mit PDF an die Kunden-E-Mail).
- **Rechnungsliste:** Status direkt per Auswahlliste, pro Zeile „Anzeigen“, „Exportieren“, „Mail“.
- **Bestehende Rechnungen importieren:** sevdesk-PDFs auswählen → prüfen → übernehmen. Nummern laufen danach weiter.
- **Produkte:** eigener Reiter, in der Rechnung über „+ Aus Produkten“ einfügen.
- **Excel:** Bei Einnahmen/Ausgaben „Excel-Vorlage erstellen“ → ausfüllen → „Aus Excel importieren“.
- **Bankkonto:** Import jetzt auch als JSON (George) – mit Vorschau vor dem Übernehmen.

## Hinweis

Die Kennzahlen (E1a) bei den Kategorien sind vorausgefüllt – bitte vor der Steuererklärung mit der
aktuellen Ausfüllhilfe des BMF abgleichen. Sie lassen sich in den Einstellungen ändern.

Schrift „Jost“: SIL Open Font License (siehe `app\assets\fonts\OFL-Jost.txt`).
