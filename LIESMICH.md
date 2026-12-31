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

## Neu in Version 1.0.9

- Rund 180 statt 430 MB unter Windows: Karte und Webmail benutzen den Browser des Systems (Edge WebView2 unter Windows, WebKit/Safari am Mac)
- Im Webmail einmal neu anmelden, danach bleibst du wie bisher angemeldet
- Fehlt auf einem älteren Windows-PC die Browser-Komponente, zeigt Quittly statt der Karte einen Knopf zum Laden bei Microsoft. Alles andere läuft auch ohne
- Neues Programm-Icon

## Neu in Version 1.0.8

### E-Mails
- Rechtschreibprüfung im E-Mail-Fenster: Unbekannte Wörter sind rot unterringelt, Rechtsklick zeigt Vorschläge. Eigene Wörter lassen sich aufnehmen, Namen von Kunden kennt Quittly schon
- Auch im Browser rechts wird beim Schreiben geprüft
- „Mit KI korrekturlesen“ prüft Rechtschreibung, Grammatik und Beistriche und zeigt die Änderungen gelb. Dein Text ändert sich erst mit „Übernehmen“
- Ist ein Auftrag verknüpft, steht sein Name im Betreff. Ändern: Einstellungen → Mail, Platzhalter {auftrag}

### Rechnungen
- Beim Korrigieren einer Rechnung bleibt der Auftrag verknüpft. Im Auftrag stehen dann die stornierte und die neue Rechnung. Schon korrigierte Rechnungen werden beim ersten Start nachträglich verknüpft
- Weicht ein Entwurf von den Kundendaten ab, weil du den Kunden inzwischen geändert hast, steht das unter dem Empfänger. „Übernehmen“ holt die aktuelle Adresse und Kundennummer
- Beim Duplizieren, bei wiederkehrenden Rechnungen und wenn aus einem Angebot eine Rechnung wird, nimmt Quittly gleich die aktuellen Kundendaten

## Neu in Version 1.0.7

### Listen
- Jede Liste lässt sich selbst zusammenstellen: Klick neben dem Suchfeld auf „Spalten“ und hak an, was du sehen willst. Bei Rechnungen zum Beispiel Lieferdatum, Betreff, Noch offen oder Positionen
- Reihenfolge durch Ziehen ändern, im Fenster oder direkt an der Überschrift. Quittly merkt sich alles pro Liste
- Gilt für Aufträge, Rechnungen, Kontakte, Buchungen, Fahrten, Equipment, Produkte und Dokumente. Ohne Auswahl bleibt alles wie bisher

### Fahrten
- In der Rechnung lässt sich mit „+ Fahrt“ direkt eine neue Fahrt anlegen. Sie steht gleich als Position in der Rechnung und auch im Fahrtenbuch
- Entfernst du eine Fahrt wieder aus der Rechnung, gilt sie im Fahrtenbuch wieder als offen

## Neu in Version 1.0.6

### Anleitungen
- Die Anleitungen haben jetzt einen eigenen Punkt im Menü, direkt unter dem Steuer-Wiki. In den Einstellungen sind sie dafür weg

## Neu in Version 1.0.5

### Anleitungen und häufige Fragen
- Neu in den Einstellungen: „Anleitungen“ erklärt alle Funktionen Schritt für Schritt, mit Bildern und Suche
- Zum Beispiel: alle Wege zu einer Buchung, Vorlage erstellen, Sicherung wiederherstellen, auf einen neuen Computer umziehen
- Rechtsklick auf einen Punkt im Menü oder ein Klick auf „Anleitung“ neben der Überschrift öffnet die passende Anleitung. Sie bleibt offen, während du arbeitest

### E-Mails
- Ein Fenster für alle E-Mails: Angebot, Rechnung, Zahlungserinnerung, Terminbestätigung, Galerie, Dankeschön und freie Mail
- Die KI schreibt auf Knopfdruck einen Vorschlag, mit Du oder Sie und in deinem Stil. Beträge, Nummern und Termine setzt Quittly selbst ein, und dein Text ändert sich erst mit „Übernehmen“
- „Kopie an mich“ schickt dir dieselbe Mail als Blindkopie
- Jede Mail erscheint jetzt zuerst in diesem Fenster. Abschalten: Einstellungen → Mail

### Schlanker und schneller
- Quittly braucht über ein Drittel weniger Platz auf der Festplatte
- Lange Listen öffnen schneller und brauchen deutlich weniger Arbeitsspeicher

### Kleinigkeiten
- Das kleine i beim Logo ist weg. Der Klick auf das Logo schaltet weiterhin den Privatmodus

## Neu in Version 1.0.4

### KI liest im Hintergrund
- Neue Handy-Belege liest die KI von selbst vor, sobald sie im Ordner liegen. Beim Importieren ist der Vorschlag zu jedem Foto schon da
- Eingetragen wird dabei nichts. Ausschalten: Einstellungen → KI-Erkennung
- Was die KI schon gelesen hat, merkt sie sich auf diesem Computer und liest es nicht noch einmal

### Kontoauszug besser lesbar
- Neue Spalte „KI-Vorschlag“: Aus „BILLA DANKT 0004711 LINZ“ wird „Billa“, dazu eine passende Kategorie
- Übernommen wird nur, was du anhakst. Der Banktext bleibt in der Notiz, und deine eigenen Regeln gelten immer zuerst

### Nicht mehr warten
- Importieren und das Laden der KI haben einen Knopf „Im Hintergrund weiter“. Das Fenster geht zu, du arbeitest weiter
- Der Fortschritt steht oben in Quittly, mit einem Klick bist du zurück

## Neu in Version 1.0.3

### Layout bearbeiten wie in Word
- Menüband oben: „Start“ für Schrift, Größe, Farbe und Ausrichtung, „Einfügen“ für Textfeld, Bild, Logo, Farbfläche, Linie und QR-Code
- Doppelklick in einen Text: direkt auf dem Blatt schreiben. Die Felder rechts sind weg
- Angaben wie Rechnungsnummer, Datum oder Kunde fügst du aus einem Menü ein, auch mitten im Text
- Ein eigener Reiter zeigt die Einstellungen für das angeklickte Element, zum Beispiel die Spalten der Tabelle. Zoom unten rechts

### Vorlagen übersichtlicher
- Alle Vorlagen mit kleinem Vorschaubild, daneben „Aussehen“, „Texte“ und „Zahlung“, rechts die Vorschau
- „+ Neu“ oben links: leere Vorlage, Kopie oder aus einer vorhandenen Rechnung. Speichern und Verwerfen oben rechts

### Überall gleich zu bedienen
- Rechtsklick geht in allen Listen, auch auf leeren Flächen, und zeigt alles, was dort möglich ist
- „+ Neu“ und Filter stehen in allen Bereichen oben links, die Suche oben rechts
- Equipment und Produkte haben eine Suche, Kontakte und Produkte eine Summenzeile

### Behoben
- Beim Wechseln der Vorlage gingen ungespeicherte Änderungen ohne Nachfrage verloren
- Nach dem Speichern oder Anlegen einer Vorlage war die falsche Vorlage markiert

## Neu in Version 1.0.2

### Behoben
- Beträge, Datum, Status und Nummern werden in den Listen nicht mehr abgeschnitten, auch in kleinen Fenstern
- „Als Entwurf speichern“ und „Speichern“ schließen das Rechnungsfenster
- Ja, Nein, Speichern, Abbrechen und Tastenkürzel wie Strg und Entf sind auf Deutsch
- „Auftrag abschließen?“ kommt erst, wenn der Termin vorbei ist, kein Rechnungsentwurf mehr offen ist und nicht nur die Anzahlung bezahlt wurde
- Import: Nach dem Übernehmen steht rechts immer der Beleg, der links markiert ist. Der zuletzt benutzte Ordner wird gemerkt
- Uhrzeiten: Aus 14, 1430 oder 14.30 wird überall 14:00 bzw. 14:30
- Dokumente: „Alle Dokumente“ zeigt wirklich alle Dateien, mit dem Ordner davor
- Lieferdatum einer Rechnung aus einem Auftrag ist der Auftragstag statt heute
- „verrechnet“ zählt keine Entwürfe mehr, das &-Zeichen in Menüs und Haken wird richtig angezeigt
- Grunddaten rechnen nach einem Equipment-Kauf sofort mit dem neuen Wert

### Einfacher zu bedienen
- Knopf „Suchen“ in der Seitenleiste: findet Kunden, Aufträge, Rechnungen und Buchungen (Strg+K)
- „Einstellungen“ ist auch in niedrigen Fenstern ohne Scrollen sichtbar
- Übersicht: Ein Klick auf eine Aufgabe zeigt genau die betroffenen Einträge
- Rechnung bezahlt ohne passenden Bankumsatz: „Überwiesen“ ist vorausgewählt statt „Bar“. Der Umsatz wird beim nächsten Kontoauszug vorgeschlagen
- „In Kalender“ öffnet den Termin direkt in deinem Kalender, mit der Endzeit aus dem Auftrag
- Kalkulation: Fixkosten und Equipment stecken bei neuen Kalkulationen schon im Stundensatz und werden nicht doppelt gerechnet. Bestehende Kalkulationen behalten ihren Preis und zeigen einen Hinweis
- Kontakte: Suchfeld, deine eigenen Daten stehen immer oben
- Fahrtenbuch: Hinweis, wenn der Satz über dem amtlichen Kilometergeld liegt

### Zusammengelegt
- „Vorlagen“ und „Vorlagen-Editor“ sind ein Reiter: Vorlage wählen, dann „Layout bearbeiten …“
- „Paket für die Steuerberatung“ und „Jahresabschluss“ sind ein Punkt. Ein Klick in der Checkliste führt direkt zur offenen Stelle
- „Ansprechpartner“ und „Kontakt Location“ im Auftrag sind jetzt „Kontakt vor Ort“. Bestehende Angaben bleiben erhalten
- Equipment: Leere doppelte Ordner wie „Beleuchtung“ und „Licht & Effekte“ erscheinen nur einmal. Rechtsklick → „Zusammenführen mit“ für Ordner mit Geräten

### Rechnungen erkennen & Vorlagen
- Fotos und Scans von Rechnungen werden deutlich besser gelesen. Unsichere Beträge sind markiert
- Vorlage aus einer Rechnung: Farbverläufe, gedrehte Texte, gestrichelte Linien und passende Schriften werden übernommen
- Layout bearbeiten: Text drehen und unterstreichen, Farbverläufe, gestrichelte Linien. PNG-Bilder ohne Hintergrund bleiben durchsichtig

## Neu in Version 1.0.1

### Importieren
- Derselbe Beleg zweimal im selben Import wird erkannt und nicht mehr automatisch angehakt
- Kontoauszug und Belege gemeinsam: Auch schon bearbeitete Belege werden danach neu verglichen, statt die Ausgabe doppelt zu buchen
- Belege in Dollar oder anderen Währungen suchen die richtige Buchung über Händler und Datum statt über den gleichen Betrag
- Einkäufe, auf denen dein Name öfter steht, gelten nicht mehr als eigene Rechnung. „Neue Ausgabe“ ist immer wählbar
- Fehlt das Datum, wird nicht mehr still das heutige genommen
- Seiten zusammenfassen: Alle Seiten werden gemeinsam gelesen, eigene Rechnungen kommen mit allen Seiten an
- Mehrere Belege in einem PDF: Quittly warnt und teilt das PDF auf Wunsch in einzelne Seiten
- Handy-Belege, die schon gebucht sind, und Mahnungen lassen sich direkt aus dem Handy-Ordner wegräumen
- Gutschriften: Kategorie und passender Kauf werden vorgeschlagen
- Schließen fragt nach, wenn du etwas geändert, aber noch nicht übernommen hast
- „Alle vollständigen anhaken“ lässt Zeilen ohne Kategorie und mögliche Doppelte frei
- „Alle Felder …“ lässt sich auch mit „Letzten Import rückgängig“ zurücknehmen

### KI & Belege
- Die KI liest nur noch Belege, die noch nicht vorhanden sind, und überschreibt nie, was du schon geändert hast
- Beleg direkt in der Buchung: Alles erscheint als Vorschlag zum Anklicken, einzeln oder mit „Alles vom Beleg übernehmen“
- Warnung, wenn ein Beleg schon an einer anderen Buchung hängt oder die Ausgabe vielleicht schon gebucht ist

## Neu in Version 1.0.0

### Importieren
- Ein Fenster für alles: Kontoauszug, Rechnungen, Belege, Fotos, Handy-Belege, Excel und sevdesk, auch gemischt. Quittly liest die Dateien, vergleicht sie mit deinen Daten und schlägt etwas vor. Gespeichert wird erst nach deiner Bestätigung
- Belege werden auch von Fotos und Scans gelesen (Händler, Datum, Betrag, Nummer)
- Schon selbst eingetragene Buchungen werden beim Kontoauszug verknüpft statt doppelt gebucht
- „Letzten Import rückgängig“ setzt die Daten auf den Stand vor dem Import zurück
- KI-Erkennung zum freiwilligen Einrichten mit einem Knopf. Läuft nur auf deinem Computer und macht nur Vorschläge
- Während die KI liest, siehst du, welcher Beleg gerade dran ist und wie weit sie ist. „Ohne KI weiter“ bricht ab
- Die KI liest auch Belege, die du direkt an eine Buchung hängst, und schlägt Betrag, Datum, Text und Kategorie zum Anklicken vor

### Rechnungen
- Vorlagen-Editor als eigener Reiter (Übersicht, Vorlagen, Vorlagen-Editor): Elemente verschieben, Texte, Linien, Farbflächen und Bilder einfügen, Schriften und Farben wählen
- Vorlage aus einer vorhandenen Rechnung erstellen (PDF oder Bild)
- Rabatt als eigene Zeile auf der Rechnung
- Grundpreis, z. B. 100 € für die erste Stunde, jede weitere 60 €
- „Rest erlassen“ per Rechtsklick, wenn ein Kunde ein paar Euro zu wenig zahlt. Die Rechnung gilt dann als bezahlt, als Einnahme zählt nur, was wirklich gekommen ist
- „PDF öffnen“ bei allen Dokumenten

### Kalkulation & Timer
- Grunddaten mit drei Fragen und Vorschlägen aus deinen Buchungen, Häkchen „Fixkosten“ bei Ausgaben
- Nachkalkulation frei bearbeitbar, startet mit der alten Kalkulation, mit Knopf „Vom Auftrags-Timer übernehmen“. Wird im Auftrag gespeichert
- Timer vergessen? Quittly fragt beim Beenden und nach mehr als 10 Stunden nach
- Mehrere Fahrten auf einmal eintragen, „Alles auswählen“ beim Equipment

### Darstellung
- Mehr Abstand in allen Fenstern und Menüs, Überschriften kleben nicht mehr am Kasten darunter
- Große Fenster scrollen auf kleinen Bildschirmen, die Knöpfe unten bleiben immer sichtbar

### Hilfe
- Kleines i mit kurzer Erklärung an vielen Stellen (abschaltbar)
- Steuer-Wiki: Reverse Charge, Firmenkunden in der EU, Investitionsfreibetrag, private Geräte einlegen

### Fehler behoben
- Rechnungssumme: gerundet wird jetzt jede Zeile einzeln, damit die Zeilen die Summe ergeben. Fertige Rechnungen behalten ihren Betrag
- Korrigierte Rechnungen: die Zahlung zieht immer mit, auch Bargeld
- Rückgaben und Preisnachlässe bei Geräten und Ausgaben werden richtig zugeordnet
- Verkauftes oder kaputtes Equipment: Restwert und Abschreibung im richtigen Jahr
- Zwei gleiche Umsätze am selben Tag werden beide importiert
- Zahlungsabgleich: nur noch eindeutige Treffer gelten als sicher
- Monatliche Buchungen am 31. bleiben am Monatsende
- Kilometergeld endet bei 30.000 km im Jahr; PayPal-Gebühren werden vorgeschlagen; Versicherungsersatz zählt nicht zur Kleinunternehmer-Grenze
- Rechnungspositionen verschieben: Die Zeile ging dabei verloren
- PDF-Import: Kundennummer oder Überschrift wurde manchmal als Rechnungsnummer genommen

## Neu in Version 0.17.1

### Einstellungen
- Neu geordnet: Firma, Darstellung & Anpassen, Buchhaltung & Texte (mit Buchhaltung, Rechnungen, Angebote, Mail, Aufträge), Sicherung, Passwörter, Versionen
- Eine Leiste unten für alles: Übernehmen (speichern und bleiben), Speichern (speichern und zurück), Abbrechen (verwerfen und zurück). Beim Verlassen mit ungespeicherten Änderungen fragt Quittly nach
- Auswahllisten an einem Ort: Auftrags-Status, Auftragsarten, Packlisten, Einheiten, Zahlungsarten, Equipment-Gruppen, Anreden und Rechtsformen selbst festlegen. Auch direkt im Dropdown über „Anpassen …“
- Eigene Zahlungsarten wie PayPal oder Kreditkarte: Du legst fest, ob sie zum Bankkonto oder zur Kassa zählen

### Mail
- Mail im Browser: Quittly versucht, das PDF selbst an die Mail zu hängen, und prüft, ob es wirklich drin ist („PDF ist angehängt“ oder „PDF ist noch nicht angehängt“). Klickst du ohne PDF auf „Senden“, kommt eine Rückfrage

### Fehler behoben
- „Format ändern …“ bei den Rechnungs- und Angebotsnummern in den Einstellungen hat einen Fehler gemeldet
- Equipment: Rechtsklick auf die Spaltenüberschrift → „Spaltenbreiten passend machen“ hat einen Fehler gemeldet
- Equipment-Gruppen und Auftrags-Status umbenennen: Geräte bzw. Aufträge ziehen immer richtig mit, auch beim Tauschen von zwei Namen

## Neu in Version 0.17

### Neu
- Steuer-Wiki (Menü → Ablage): die wichtigsten Steuerregeln für Kleinunternehmer in Österreich, kurz erklärt, mit Beispiel, Gesetzesstelle, Links zu offiziellen Seiten und „So rechnet Quittly“. Mit Suchfeld (z. B. „gwg“), funktioniert ohne Internet
- Handy-Belege: einmal einen Ordner in einer beliebigen Cloud wählen (Einstellungen → Buchhaltung oder Importieren …). Am Handy hineinscannen, Quittly meldet „neue Handy-Belege“ in der Übersicht. Beleg ansehen, neue Buchung anlegen oder an eine bestehende hängen, auch mehrere Seiten zusammen. PDFs und Bilder, iPhone-Fotos (HEIC) werden in JPG umgewandelt. Erledigte Originale wandern in „Erledigt“ oder in den Papierkorb
- Garantie beim Equipment: „Garantie bis“ mit Schnellwahl 1, 2, 3 oder 5 Jahre ab Kauf, eigene Spalte, Filter „Noch Garantie“ und Hinweis in der Übersicht 30 Tage vor Ablauf
- Kontostand abgleichen: Klick auf den Kontostand in den Buchungen, echten Kontostand eingeben, Quittly rechnet das Startkapital aus. Stimmt es später nicht mehr, siehst du den Unterschied. Zählt nie als Einnahme

### Rechnungen & Angebote
- Voraussichtliche Rechnungsnummer: sichtbar im Rechnungsfenster, in der Vorschau (grau) und in der Liste. Fix wird sie erst beim Fertigstellen
- Nummernformat zum Zusammenklicken (Einstellungen → Rechnungen & Texte oder Klick auf die Nummer): Text, Jahr, Trennzeichen, Stellen, nächste Nummer, mit Vorschau. Bestehende Nummern ändern sich nie
- „Fällig am“ ist jetzt abschaltbar: Dann steht „sofort fällig“ auf der Rechnung und sie wird nicht von selbst „Überfällig“. Pro Vorlage voreinstellbar
- Zahlungstext direkt in der Rechnung änderbar, ohne die Vorlage anzufassen
- Fertige Rechnungen aus Quittly lassen sich nicht mehr ändern oder löschen, nur stornieren oder korrigieren. Importierte Rechnungen kannst du weiterhin berichtigen und löschen

### Fehler behoben
- Rückfragen mit eigenen Knöpfen haben nicht reagiert: Löschen, Stornieren und „Festschreiben“ aus der Rechnungsliste, „Datenordner wechseln“ und „Anzeigen“ nach dem Speichern eines Auftrags
- Mac: Das Update nimmt nie mehr die Datei für den falschen Chip. Ein Mac mit Apple-Chip, auf dem gerade die Intel-Version läuft, wechselt beim nächsten Update zurück
- PDF-Vorschau: Bei bestimmten Fenstergrößen konnte das Programm hängen bleiben, weil der Rollbalken endlos ein- und ausgeblendet wurde
- Dunkles Design: leere Kästchen sind jetzt sichtbar; Plus und Minus bei der Vorschau sind wieder da
- Zahlungsziel 0 Tage: Auf der Rechnung stand trotzdem „7 Tage“. Der Text richtet sich jetzt immer nach dem eingestellten Datum
- Duplizierte Rechnungen bekommen wieder das richtige Zahlungsziel statt „heute“
- GWG-Grenze: Es zählt der volle Preis eines Geräts, auch wenn du wegen Privatnutzung nur einen Teil absetzt
- Kleinunternehmer-Grenze: Verkäufe von eigenem Equipment zählen nicht mehr mit
- E1a-Export: Vergleich mit der Pauschalierung berücksichtigt die Höchstbeträge

### Lizenz
- Quittly ist jetzt Open Source unter der GNU General Public License 3.0. Hinweise und Grenzen des Programms stehen im Steuer-Wiki unter „Was Quittly nicht kann“

## Neu in Version 0.16.3

- **Browser-Tabs** in der Mail-Leiste: „+“ (Strg+T) öffnet einen Tab mit Adresszeile, Strg+W schließt ihn. Postfächer sind feste
  Tabs links; hinzufügen/entfernen über „⋯“.
- **E-Mails im Browser statt im Mailprogramm:** im E-Mail-Fenster „Im Browser rechts öffnen“ oder fest unter Einstellungen →
  Rechnungen & Texte → „E-Mails öffnen“. Bei Outlook und Gmail sind die Felder ausgefüllt; bei anderen Anbietern gibt es
  Knöpfe zum Kopieren. Das PDF nimmt Quittly beim Klick auf „Anfügen“ automatisch.
- **Zuklappen:** schmaler Streifen am linken Rand der Leiste oder Strg+M.
- **Behoben:** Fehlermeldung, wenn eine Seite ein neues Fenster öffnen wollte (z. B. die Anmeldung).

## Neu in Version 0.16.2

- **Neues Icon:** der Adler. Icon und Schriftzug färben sich im Programm mit dem Farbschema mit; Desktop-Symbol und
  Installer bleiben orange. Alle Emojis sind durch einheitliche Linien-Icons ersetzt.
- **Kundenakte:** Kontakt doppelklicken → Umsatz, offener Betrag, Aufträge und Rechnungen auf einen Blick
  (Reiter „Stammdaten“ = bisheriges Formular).
- **Aufträge → Kalender:** Monatsansicht mit Terminen und Lieferterminen.
- **Kalkulationen → Nachkalkulation:** geplant gegen tatsächlich, mit echtem Stundenlohn.
- **SVS-Grenze** in der Übersicht. Betrag: Einstellungen → Buchhaltung (Wert für 2026 ist eingetragen, bitte jährlich prüfen).
- **Equipment verkauft?** Bearbeiten → Verkaufspreis → „Einnahme anlegen …“.
- **Exportieren & Abschluss:** ein Fenster für alles. Das Steuerberater-Paket enthält jetzt Equipment und Fahrtenbuch.
- **Doppelte Abos:** Quittly erkennt, wenn eine wiederkehrende Buchung auch über den Bankimport kommt
  (Buchungen → Rechtsklick → „Vorschlag übernehmen“ oder „Nicht doppelt“).
- **Behoben:** offener Betrag bei Teilzahlungen, Prüfung beschädigter Sicherungen, Text zur 55.000-€-Grenze.

## Neu in Version 0.16.1

**Aufgeräumt: klarer Aufbau, neue Kalkulation, Fehler behoben**

### Aussehen & Bedienung
- Menü nach Arbeitsablauf: Arbeit (Übersicht, Aufträge, Angebote & Rechnungen, Kontakte), Geld (Buchungen, Fahrtenbuch, Equipment), Preise (Kalkulation & Produkte), Ablage (Dokumente)
- Jeder Bereich gleich aufgebaut: ein Knopf „+ Neu“, daneben Filter und Suche – alle anderen Aktionen im Rechtsklick (bei mehreren markierten Zeilen nur das, was für mehrere geht)
- Import-Knöpfe in den Bereichen entfernt – importiert wird über „Importieren …“ unten links (oder Datei ins Fenster ziehen)
- Neues Datumsfeld überall: frei tippen (3.5. · 030525 · 3.5.25), h = heute, g = gestern, ↑/↓ = ±1 Tag, Kalender-Knopf; Ungültiges wird rot markiert statt still verworfen

### Rechnungen & Angebote
- Bereich „Angebote & Rechnungen“ mit Unterreitern Übersicht und Vorlagen (Vorlagen-Editor direkt eingebaut)
- Rechtsklick: Öffnen, PDF, E-Mail, Angebot → Rechnung, als bezahlt markieren, Mahnung, Korrigieren, Duplizieren, als wiederkehrende Rechnung einrichten, Status setzen, Löschen

### Buchungen & Bank
- „Zahlungen abgleichen“ und „Wiederkehrend“ sind jetzt im Rechtsklick; passende Rechnungen stehen als -Vorschlag direkt in der Zeile
- Rechtsklick: Kategorie setzen, privat/betrieblich, Regel erstellen, Belege, Auftrag/Kontakt öffnen – auch für mehrere Buchungen

### Neu: Kalkulation & Produkte
- Grunddaten: Stundensätze pro Tätigkeit, Equipment-Abnutzung pro Einsatz (Werte aus dem Equipment), Fixkosten pro Jahr (Vorschlag aus den Buchungen), Aufschlag, Mindest-Stundensatz
- Kalkulation aus Bausteinen: Leistungen, Equipment anhaken, Material, Fahrt – mit Selbstkosten, Preis und effektivem Stundenlohn
- Aus einer Kalkulation direkt ein Produkt, ein Angebot oder eine Rechnung machen (pauschal, vereinfacht oder detailliert)

### Aufträge
- Der Kalkulations-Reiter im Auftrag ist weg – Kalkulieren geht jetzt zentral unter Kalkulation & Produkte
- Timer: Tätigkeit wählbar (optional) – die Zeit wird mit dem Stundensatz aus den Grunddaten bewertet („Wert der Arbeit“); offene Stunden kommen mit dem richtigen Satz auf die Rechnung
- Branchen-Felder stehen jetzt bei „Ablauf & Wünsche“ statt in einem eigenen Reiter
- Rechtsklick in der Auftragsliste: + Angebot, + Rechnung, Ordner, Kunde, Status setzen, Löschen

### Fehler behoben
- Timer: „Pause“ setzt die Anzeige nicht mehr auf 0 zurück
- Kein Fehler „Cannot operate on a closed database“ mehr beim Schließen
- Datum ließ sich manchmal nicht verstellen (Tastatur/Kalender reagierten nicht)
- Mail-Leiste: Microsoft-/Outlook-Anmeldung („contextID … matching cookie“) – Anmelde-Fenster öffnen jetzt im selben Profil; neu: „Anmeldung zurücksetzen“

## Neu in Version 0.16

**Mehr Freiheit, Kalkulation, Zeiterfassung und Privatmodus**

### Rechnungen & Angebote
- Angebote bleiben immer bearbeitbar – beim Speichern wird das PDF neu erstellt, die alte Fassung bleibt als „…_v1.pdf“
- Fertige Rechnungen: „Trotzdem bearbeiten …“ (alte PDF-Fassung wird aufgehoben; „Korrigieren“ bleibt der saubere Weg)
- Entwürfe als PDF exportieren oder mailen – mit Wasserzeichen „ENTWURF“, ohne Nummer
- Als bezahlt markieren auch ohne Buchung (z. B. schon anders gebucht)
- Angebot → Rechnung behält den Auftrag und zieht fertige Anzahlungen automatisch ab
- Nichts wird doppelt verrechnet: Verlängerung, Miete und Fahrten, die schon auf einer Rechnung des Auftrags stehen, werden nicht nochmal übernommen
- Zahlungsziel pro Kunde (beim Kontakt) – Fälligkeit stellt sich automatisch ein
- Positionen per Ziehen mit der Maus umsortieren
- Neue Spalte „Auftrag“ in der Rechnungsliste, Summenzeile (Rechnungen, davon offen, Angebote)

### Aufträge
- Ein gemeinsames „+ Rechnung ▾“: alles aus dem Auftrag, Anzahlung, Schlussrechnung, nur Verlängerung oder leer
- „Noch offen“ im Auftrag stimmt jetzt (ohne Entwürfe, mit Teilzahlungen)
- Status-Vorschläge mit einem Klick (z. B. „Angebot angenommen – Auftrag auf Gebucht setzen?“) – nie automatisch
- Neuer Reiter „Kalkulation“: Zeit, Material, Fahrt, Miete und interne Posten; Übernahme ins Angebot/in die Rechnung als Pauschale, vereinfacht oder detailliert – interne Posten sieht der Kunde nie
- Neuer Reiter „Zeiten“: Timer mit Start/Pause/Stopp, läuft weiter wenn das Fenster zu ist (unten rechts), Zeiten nachtragen und bearbeiten, offene Stunden auf die Rechnung, Vergleich mit der Kalkulation und tatsächlicher Stundenlohn
- Warnung, wenn am selben Tag schon ein Auftrag ist; Ort-Vorschläge aus früheren Aufträgen; Ansprechpartner vom Kunden mit einem Klick
- Eigene Felder je Branche (z. B. DJ: Gästeanzahl, Moderation; Handwerk: Baustelle, Material) – auch in der Auftragsmappe

### Buchungen & Bank
- Steuerjahr abweichend vom Zahlungsdatum (mit Hinweis zur 15-Tage-Regel am Jahreswechsel) und Leistungsdatum
- Übersicht umschaltbar: nach Zahlungsdatum (Steuer) oder nach Leistungsdatum
- Vorschläge mit einem Klick: Kategorie wie zuletzt beim Kontakt, passender Auftrag, Beschreibung ergänzen
- Buchungen mit 0 € möglich; Belege einfach ins Buchungsfenster ziehen
- Rechnung (Zeile oder eigene Rechnungs-PDF) auf eine Buchung ziehen = Zahlung zuordnen

### Fahrtenbuch & Karte
- Fahrt: „Aus Auftrag übernehmen“, letzte Ziele mit einem Klick, Rückfahrt anlegen, Ziel-Vervollständigung
- Nur noch die Kilometer sind Pflicht (Zweck kann später ergänzt werden)
- Beide km-Sätze nebeneinander in den Einstellungen: deiner (Steuer) und der für Kunden (Rechnung)

### Kontakte
- Warnung bei möglichen Duplikaten (gleicher Name, Firma oder E-Mail), Ort aus der Postleitzahl

### Filter & Listen
- Filter in Buchungen, Rechnungen, Aufträgen und Fahrtenbuch: Monat, Quartal, eigener Zeitraum, Kunde/Kontakt, Status, Kategorie – mit Summen
- „nach Monaten“ gruppiert jede Liste mit Zwischensummen
- Das Jahr oben links gilt jetzt in allen Listen
- Doppelklick auf Verknüpftes öffnet es direkt (Kunde, Auftrag, Rechnung in Buchungen, Rechnungen, Fahrten und Aufträgen)
- Drag & Drop: Buchungen, Fahrten und Rechnungen auf einen Auftrag ziehen (beim Ziehen über das Menü links springt Quittly hin), Dateien auf einen Auftrag = in dessen Ordner, Belege aufs Equipment, Kontoauszug ins Fenster = Import

### Neu: Privatmodus 
- Klick aufs Logo (oder Strg+Umschalt+P): private Einnahmen/Ausgaben, Fahrten und Aufträge werden mitgezeigt – alle Summen inkl. Kleinunternehmer-Grenze sind dann Privat + Unternehmen
- Private Einträge kommen nie in Gewinn-/Verlustrechnung, E1a oder andere Steuer-Exporte; Rechnungen und Bankimport sind immer Unternehmen

### Neu: Produkte & Preise
- Bereich „Produkte & Preise“ mit Kalkulations-Vorlagen und Stundensatz-Rechner (was du mindestens verlangen solltest)

### Vorschau
- Vorschau für fast alle Dateien: PDF, Bilder, RAW (eingebettetes Vorschaubild von Canon, Nikon, Sony, Fuji …), Excel, CSV, Word, PowerPoint (Text), Textdateien und Videos
- Zoom in jeder Vorschau: Strg + / Strg − / Strg 0, Strg + Mausrad oder Knöpfe – wird pro Bereich gemerkt; Bild mit der Maus verschieben

### Neu: Mail & Passwörter
- Mail-Seitenleiste (Knopf „Mail“ oder Strg+M): Webmail (Outlook, GMX, web.de, deine Domain …) rechts neben Quittly, mehrere Postfächer, angemeldet bleiben; Anhänge landen in einer Liste und lassen sich auf Buchungen/Aufträge ziehen (Gmail blockiert meist)
- Passwort-Tresor (Einstellungen → Passwörter): verschlüsselt mit Master-Passwort, sperrt sich selbst, kopierte Passwörter werden nach 30 Sekunden gelöscht

### Aussehen & Bedienung
- Branchen-Theme: mehr Branchen (Musiker/Band, Handwerk, Grafik & Design), Symbole im Menü passend zur Branche, Felder anderer Branchen zuschaltbar
- Versionsverlauf zum Aufklappen, nach Themen sortiert
- Update-Fehler verständlich erklärt (z. B. keine Verbindung zu GitHub); die automatische Suche meldet sich bei Verbindungsproblemen gar nicht
- Neue Tastenkürzel: Strg+M (Mail), Strg+Umschalt+P (Privatmodus), Strg +/−/0 (Zoom)

Hinweis: Für den Passwort-Tresor ist ein neues Paket nötig (`cryptography`) – `start.bat` bzw. der Installer erledigen das automatisch.

## Neu in Version 0.15.2

- Automatische Updates: Quittly sucht beim Start (einmal am Tag) nach einer neuen Version und installiert sie auf Wunsch mit einem Klick
- Einstellungen → Versionen: „Jetzt nach Updates suchen“, automatische Suche ein/aus, Versionen überspringen (und wieder anbieten)
- Neue Versionen werden automatisch auf GitHub gebaut (Windows-Installer, Mac für Apple-Chip und Intel) – kein eigenes Bauen mehr nötig

Downloads und alle Versionen: https://github.com/JakobTraxler/Quittly/releases

## Neu in Version 0.15.1

- Eine Zahlung für mehrere Rechnungen: Buchungen → Mehr ▾ → „Rechnungen zuordnen …“ – Betrag verteilen, auch Teilzahlungen; die Buchung bleibt eine Buchung wie am Kontoauszug
- Rechnung auf „Bezahlt“: neuer Knopf „Sammelzahlung / Teilzahlung …“; Rechnungsliste zeigt „teilw. – offen …“, Mahnungen ziehen Bezahltes ab
- Bankimport/Abgleich erkennt Sammelzahlungen (mehrere Rechnungsnummern im Verwendungszweck oder passende Summe beim selben Kunden)
- Kontakt löschen, der noch verwendet wird: auf anderen Kontakt übertragen (Duplikate zusammenführen, fehlende Angaben übernehmen) oder ohne Kontakt lassen (Buchungen werden markiert, Hinweis in der Übersicht)
- Neuer Einstellungs-Reiter „Tastenkürzel“: alle Kürzel beschrieben und frei änderbar (Strg+N neu, Strg+F suchen, Strg+K überall suchen, Entf löschen, Strg+1…9 Bereiche, Strg+S speichern …)
- Überall suchen (Strg+K): Kunden, Aufträge, Rechnungen und Buchungen in einem Suchfeld – Enter öffnet
- Beleg (PDF/Foto) einfach auf eine Buchungszeile ziehen – wird angehängt
- Schneller: Buchungsliste baut sich bei vielen Buchungen ein Vielfaches schneller auf (Kategorie-Auswahl erst beim Anklicken), Programmstart 1–2 s schneller (Karte lädt erst bei Bedarf), Zahlungsvorschläge werden zwischengespeichert, Datenbank-Indizes

## Neu in Version 0.15

- Karte beim Kunden: Knopf neben der Adresse – Pin auf der Karte, Entfernung und Fahrzeit von deiner Startadresse, „+ Fahrt anlegen“ und „In Google Maps öffnen“
- Karte im Auftrag neben „Ort“ (ohne Ort: Kundenadresse); „+ Fahrt anlegen“ verknüpft die Fahrt gleich mit dem Auftrag
- Karten laden nur auf Knopfdruck und haben jetzt abgerundete Ecken
- Auftrag: Häkchen „= Kundenadresse“ beim Ort – übernimmt die Adresse des Kunden automatisch
- Location & Technik: Fotos der Location (hineinziehen, Doppelklick öffnet groß), optional in der Auftragsmappe
- Galerie-Link mit Passwort (sichtbar), „Kopieren“ und „An Kunden …“ mit fertigem E-Mail-Text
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
- Auftragsmappe: alle Infos zum Auftrag als ein PDF – Bereiche per Häkchen wählbar (wird gemerkt), danach öffnen, per E-Mail senden oder teilen (WhatsApp, Smartphone-Link …)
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
- **Wiederkehrend:** Buchungen → Mehr ▾ bzw. Rechnungen → „Wiederkehrende …“.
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
  „ohne Buchung“ zeigt Belege, die zu keiner Buchung mehr gehören.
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
- **Kategorie-Regeln** (z. B. „ADOBE“ → Abos) – automatisch beim Import; Bankkonto → „Regel aus Auswahl“.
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
  Rechnungen → „Vorlagen …“ → „Gestaltung“. Farbe pro Vorlage frei wählbar.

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
  Doppelklick auf öffnet den Beleg.
- **Bank-Import:** Vorschau mit Häkchen – schon vorhandene Umsätze und 0-€-Infozeilen werden nicht angehakt.
- **Vorlagen** für Rechnungen/Angebote mit Live-Vorschau (Rechnungen → „Vorlagen …“).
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
Wörterbuch: igerman98 von Björn Jacke, GPL 2 oder 3 (siehe `app\assets\woerterbuch\LIZENZ.txt`).
