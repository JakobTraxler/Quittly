"""Versionsverlauf – wird in den Einstellungen unter „Versionen“ angezeigt.
Neue Version: oben einen Eintrag ergänzen und core.VERSION anpassen."""
import html

VERSIONEN = [
    ("1.0.9", "Dezember 2026", "Weniger als halb so groß, neues Icon", {
        "Programm": [
            'Quittly braucht unter Windows nur noch rund 180 statt 430 MB. Karte und Webmail benutzen jetzt den Browser, der auf dem Rechner schon da ist: Edge unter Windows, Safari am Mac',
            'Neues Programm-Icon: ein Q mit den zwei Strichen vom €. Im Programm nimmt es weiter die Farbe deines Farbschemas an',
        ],
        "Webmail": [
            'Bedienung wie bisher. Du musst dich im Webmail einmal neu anmelden, weil die alte Anmeldung zum früheren Browser gehört',
            'Sicherheitsupdates für den Browser kommen jetzt automatisch von Microsoft bzw. Apple',
            'Hängt sich das PDF unter Windows einmal nicht von selbst an, zieh es aus dem Streifen über der Mail hinein',
        ],
    }),
    ("1.0.8", "Dezember 2026", "Rechtschreibprüfung für E-Mails", {
        "E-Mails": [
            'Rechtschreibprüfung im E-Mail-Fenster: Unbekannte Wörter sind rot unterringelt, Rechtsklick zeigt Vorschläge. Eigene Wörter lassen sich aufnehmen, Namen von Kunden kennt Quittly schon',
            'Auch im Browser rechts wird beim Schreiben geprüft',
            '„Mit KI korrekturlesen“ prüft Rechtschreibung, Grammatik und Beistriche und zeigt die Änderungen gelb. Dein Text ändert sich erst mit „Übernehmen“',
            'Ist ein Auftrag verknüpft, steht sein Name im Betreff. Ändern: Einstellungen → Mail, Platzhalter {auftrag}',
        ],
        "Rechnungen": [
            'Beim Korrigieren einer Rechnung bleibt der Auftrag verknüpft. Im Auftrag stehen dann die stornierte und die neue Rechnung. Schon korrigierte Rechnungen werden beim ersten Start nachträglich verknüpft',
            'Weicht ein Entwurf von den Kundendaten ab, weil du den Kunden inzwischen geändert hast, steht das unter dem Empfänger. „Übernehmen“ holt die aktuelle Adresse und Kundennummer',
            'Beim Duplizieren, bei wiederkehrenden Rechnungen und wenn aus einem Angebot eine Rechnung wird, nimmt Quittly gleich die aktuellen Kundendaten',
        ],
    }),
    ("1.0.7", "Dezember 2026", "Listen selbst zusammenstellen", {
        "Listen": [
            'Jede Liste lässt sich selbst zusammenstellen: Klick neben dem Suchfeld auf „Spalten“ und hak an, was du sehen willst. Bei Rechnungen zum Beispiel Lieferdatum, Betreff, Noch offen oder Positionen',
            'Reihenfolge durch Ziehen ändern, im Fenster oder direkt an der Überschrift. Quittly merkt sich alles pro Liste',
            'Gilt für Aufträge, Rechnungen, Kontakte, Buchungen, Fahrten, Equipment, Produkte und Dokumente. Ohne Auswahl bleibt alles wie bisher',
        ],
        "Fahrten": [
            'In der Rechnung lässt sich mit „+ Fahrt“ direkt eine neue Fahrt anlegen. Sie steht gleich als Position in der Rechnung und auch im Fahrtenbuch',
            'Entfernst du eine Fahrt wieder aus der Rechnung, gilt sie im Fahrtenbuch wieder als offen',
        ],
    }),
    ("1.0.6", "Dezember 2026", "Anleitungen im Menü", {
        "Anleitungen": [
            'Die Anleitungen haben jetzt einen eigenen Punkt im Menü, direkt unter dem Steuer-Wiki. In den Einstellungen sind sie dafür weg',
        ],
    }),
    ("1.0.5", "Dezember 2026", "Anleitungen, Mail-Vorschläge und schlanker", {
        "Anleitungen und häufige Fragen": [
            'Neu in den Einstellungen: „Anleitungen“ erklärt alle Funktionen Schritt für Schritt, mit Bildern und Suche',
            'Zum Beispiel: alle Wege zu einer Buchung, Vorlage erstellen, Sicherung wiederherstellen, auf einen neuen Computer umziehen',
            'Rechtsklick auf einen Punkt im Menü oder ein Klick auf „Anleitung“ neben der Überschrift öffnet die passende Anleitung. Sie bleibt offen, während du arbeitest',
        ],
        "E-Mails": [
            'Ein Fenster für alle E-Mails: Angebot, Rechnung, Zahlungserinnerung, Terminbestätigung, Galerie, Dankeschön und freie Mail',
            'Die KI schreibt auf Knopfdruck einen Vorschlag, mit Du oder Sie und in deinem Stil. Beträge, Nummern und Termine setzt Quittly selbst ein, und dein Text ändert sich erst mit „Übernehmen“',
            '„Kopie an mich“ schickt dir dieselbe Mail als Blindkopie',
            'Jede Mail erscheint jetzt zuerst in diesem Fenster. Abschalten: Einstellungen → Mail',
        ],
        "Schlanker und schneller": [
            'Quittly braucht über ein Drittel weniger Platz auf der Festplatte',
            'Lange Listen öffnen schneller und brauchen deutlich weniger Arbeitsspeicher',
        ],
        "Kleinigkeiten": [
            'Das kleine i beim Logo ist weg. Der Klick auf das Logo schaltet weiterhin den Privatmodus',
        ],
    }),
    ("1.0.4", "Dezember 2026", "KI arbeitet im Hintergrund, Kontoauszug lesbar", {
        "KI liest im Hintergrund": [
            'Neue Handy-Belege liest die KI von selbst vor, sobald sie im Ordner liegen. Beim Importieren ist der Vorschlag zu jedem Foto schon da',
            'Eingetragen wird dabei nichts. Ausschalten: Einstellungen → KI-Erkennung',
            'Was die KI schon gelesen hat, merkt sie sich auf diesem Computer und liest es nicht noch einmal',
        ],
        "Kontoauszug besser lesbar": [
            'Neue Spalte „KI-Vorschlag“: Aus „BILLA DANKT 0004711 LINZ“ wird „Billa“, dazu eine passende Kategorie',
            'Übernommen wird nur, was du anhakst. Der Banktext bleibt in der Notiz, und deine eigenen Regeln gelten immer zuerst',
        ],
        "Nicht mehr warten": [
            'Importieren und das Laden der KI haben einen Knopf „Im Hintergrund weiter“. Das Fenster geht zu, du arbeitest weiter',
            'Der Fortschritt steht oben in Quittly, mit einem Klick bist du zurück',
        ],
    }),
    ("1.0.3", "Dezember 2026", "Layout bearbeiten wie in Word, Rechtsklick überall", {
        "Layout bearbeiten wie in Word": [
            'Menüband oben: „Start“ für Schrift, Größe, Farbe und Ausrichtung, „Einfügen“ für Textfeld, Bild, Logo, Farbfläche, Linie und QR-Code',
            'Doppelklick in einen Text: direkt auf dem Blatt schreiben. Die Felder rechts sind weg',
            'Angaben wie Rechnungsnummer, Datum oder Kunde fügst du aus einem Menü ein, auch mitten im Text',
            'Ein eigener Reiter zeigt die Einstellungen für das angeklickte Element, zum Beispiel die Spalten der Tabelle. Zoom unten rechts',
        ],
        "Vorlagen übersichtlicher": [
            'Alle Vorlagen mit kleinem Vorschaubild, daneben „Aussehen“, „Texte“ und „Zahlung“, rechts die Vorschau',
            '„+ Neu“ oben links: leere Vorlage, Kopie oder aus einer vorhandenen Rechnung. Speichern und Verwerfen oben rechts',
        ],
        "Überall gleich zu bedienen": [
            'Rechtsklick geht in allen Listen, auch auf leeren Flächen, und zeigt alles, was dort möglich ist',
            '„+ Neu“ und Filter stehen in allen Bereichen oben links, die Suche oben rechts',
            'Equipment und Produkte haben eine Suche, Kontakte und Produkte eine Summenzeile',
        ],
        "Behoben": [
            'Beim Wechseln der Vorlage gingen ungespeicherte Änderungen ohne Nachfrage verloren',
            'Nach dem Speichern oder Anlegen einer Vorlage war die falsche Vorlage markiert',
        ],
    }),
    ("1.0.2", "Dezember 2026", "Fehler behoben, einfacher zu bedienen, Doppeltes zusammengelegt", {
        "Behoben": [
            'Beträge, Datum, Status und Nummern werden in den Listen nicht mehr abgeschnitten, auch in kleinen Fenstern',
            '„Als Entwurf speichern“ und „Speichern“ schließen das Rechnungsfenster',
            'Ja, Nein, Speichern, Abbrechen und Tastenkürzel wie Strg und Entf sind auf Deutsch',
            '„Auftrag abschließen?“ kommt erst, wenn der Termin vorbei ist, kein Rechnungsentwurf mehr offen ist und nicht nur die Anzahlung bezahlt wurde',
            'Import: Nach dem Übernehmen steht rechts immer der Beleg, der links markiert ist. Der zuletzt benutzte Ordner wird gemerkt',
            'Uhrzeiten: Aus 14, 1430 oder 14.30 wird überall 14:00 bzw. 14:30',
            'Dokumente: „Alle Dokumente“ zeigt wirklich alle Dateien, mit dem Ordner davor',
            'Lieferdatum einer Rechnung aus einem Auftrag ist der Auftragstag statt heute',
            '„verrechnet“ zählt keine Entwürfe mehr, das &-Zeichen in Menüs und Haken wird richtig angezeigt',
            'Grunddaten rechnen nach einem Equipment-Kauf sofort mit dem neuen Wert',
        ],
        "Einfacher zu bedienen": [
            'Knopf „Suchen“ in der Seitenleiste: findet Kunden, Aufträge, Rechnungen und Buchungen (Strg+K)',
            '„Einstellungen“ ist auch in niedrigen Fenstern ohne Scrollen sichtbar',
            'Übersicht: Ein Klick auf eine Aufgabe zeigt genau die betroffenen Einträge',
            'Rechnung bezahlt ohne passenden Bankumsatz: „Überwiesen“ ist vorausgewählt statt „Bar“. Der Umsatz wird beim nächsten Kontoauszug vorgeschlagen',
            '„In Kalender“ öffnet den Termin direkt in deinem Kalender, mit der Endzeit aus dem Auftrag',
            'Kalkulation: Fixkosten und Equipment stecken bei neuen Kalkulationen schon im Stundensatz und werden nicht doppelt gerechnet. Bestehende Kalkulationen behalten ihren Preis und zeigen einen Hinweis',
            'Kontakte: Suchfeld, deine eigenen Daten stehen immer oben',
            'Fahrtenbuch: Hinweis, wenn der Satz über dem amtlichen Kilometergeld liegt',
        ],
        "Zusammengelegt": [
            '„Vorlagen“ und „Vorlagen-Editor“ sind ein Reiter: Vorlage wählen, dann „Layout bearbeiten …“',
            '„Paket für die Steuerberatung“ und „Jahresabschluss“ sind ein Punkt. Ein Klick in der Checkliste führt direkt zur offenen Stelle',
            '„Ansprechpartner“ und „Kontakt Location“ im Auftrag sind jetzt „Kontakt vor Ort“. Bestehende Angaben bleiben erhalten',
            'Equipment: Leere doppelte Ordner wie „Beleuchtung“ und „Licht & Effekte“ erscheinen nur einmal. Rechtsklick → „Zusammenführen mit“ für Ordner mit Geräten',
        ],
        "Rechnungen erkennen & Vorlagen": [
            'Fotos und Scans von Rechnungen werden deutlich besser gelesen. Unsichere Beträge sind markiert',
            'Vorlage aus einer Rechnung: Farbverläufe, gedrehte Texte, gestrichelte Linien und passende Schriften werden übernommen',
            'Layout bearbeiten: Text drehen und unterstreichen, Farbverläufe, gestrichelte Linien. PNG-Bilder ohne Hintergrund bleiben durchsichtig',
        ],
    }),
    ("1.0.1", "Dezember 2026", "Import geprüft und verbessert: keine Doppelbuchungen, klarere Vorschläge", {
        "Importieren": [
            'Derselbe Beleg zweimal im selben Import wird erkannt und nicht mehr automatisch angehakt',
            'Kontoauszug und Belege gemeinsam: Auch schon bearbeitete Belege werden danach neu verglichen, statt die Ausgabe doppelt zu buchen',
            'Belege in Dollar oder anderen Währungen suchen die richtige Buchung über Händler und Datum statt über den gleichen Betrag',
            'Einkäufe, auf denen dein Name öfter steht, gelten nicht mehr als eigene Rechnung. „Neue Ausgabe“ ist immer wählbar',
            'Fehlt das Datum, wird nicht mehr still das heutige genommen',
            'Seiten zusammenfassen: Alle Seiten werden gemeinsam gelesen, eigene Rechnungen kommen mit allen Seiten an',
            'Mehrere Belege in einem PDF: Quittly warnt und teilt das PDF auf Wunsch in einzelne Seiten',
            'Handy-Belege, die schon gebucht sind, und Mahnungen lassen sich direkt aus dem Handy-Ordner wegräumen',
            'Gutschriften: Kategorie und passender Kauf werden vorgeschlagen',
            'Schließen fragt nach, wenn du etwas geändert, aber noch nicht übernommen hast',
            '„Alle vollständigen anhaken“ lässt Zeilen ohne Kategorie und mögliche Doppelte frei',
            '„Alle Felder …“ lässt sich auch mit „Letzten Import rückgängig“ zurücknehmen',
        ],
        "KI & Belege": [
            'Die KI liest nur noch Belege, die noch nicht vorhanden sind, und überschreibt nie, was du schon geändert hast',
            'Beleg direkt in der Buchung: Alles erscheint als Vorschlag zum Anklicken, einzeln oder mit „Alles vom Beleg übernehmen“',
            'Warnung, wenn ein Beleg schon an einer anderen Buchung hängt oder die Ausgabe vielleicht schon gebucht ist',
        ],
    }),
    ("1.0.0", "Dezember 2026", "Ein Importfenster, KI-Erkennung, Vorlagen-Editor, neue Kalkulation, mehr Abstand in allen Fenstern", {
        "Importieren": [
            'Ein Fenster für alles: Kontoauszug, Rechnungen, Belege, Fotos, Handy-Belege, Excel und sevdesk, auch gemischt. Quittly liest die Dateien, vergleicht sie mit deinen Daten und schlägt etwas vor. Gespeichert wird erst nach deiner Bestätigung',
            'Belege werden auch von Fotos und Scans gelesen (Händler, Datum, Betrag, Nummer)',
            'Schon selbst eingetragene Buchungen werden beim Kontoauszug verknüpft statt doppelt gebucht',
            '„Letzten Import rückgängig“ setzt die Daten auf den Stand vor dem Import zurück',
            'KI-Erkennung zum freiwilligen Einrichten mit einem Knopf. Läuft nur auf deinem Computer und macht nur Vorschläge',
            'Während die KI liest, siehst du, welcher Beleg gerade dran ist und wie weit sie ist. „Ohne KI weiter“ bricht ab',
            'Die KI liest auch Belege, die du direkt an eine Buchung hängst, und schlägt Betrag, Datum, Text und Kategorie zum Anklicken vor',
        ],
        "Rechnungen": [
            'Vorlagen-Editor als eigener Reiter (Übersicht, Vorlagen, Vorlagen-Editor): Elemente verschieben, Texte, Linien, Farbflächen und Bilder einfügen, Schriften und Farben wählen',
            'Vorlage aus einer vorhandenen Rechnung erstellen (PDF oder Bild)',
            'Rabatt als eigene Zeile auf der Rechnung',
            'Grundpreis, z. B. 100 € für die erste Stunde, jede weitere 60 €',
            '„Rest erlassen“ per Rechtsklick, wenn ein Kunde ein paar Euro zu wenig zahlt. Die Rechnung gilt dann als bezahlt, als Einnahme zählt nur, was wirklich gekommen ist',
            '„PDF öffnen“ bei allen Dokumenten',
        ],
        "Kalkulation & Timer": [
            'Grunddaten mit drei Fragen und Vorschlägen aus deinen Buchungen, Häkchen „Fixkosten“ bei Ausgaben',
            'Nachkalkulation frei bearbeitbar, startet mit der alten Kalkulation, mit Knopf „Vom Auftrags-Timer übernehmen“. Wird im Auftrag gespeichert',
            'Timer vergessen? Quittly fragt beim Beenden und nach mehr als 10 Stunden nach',
            'Mehrere Fahrten auf einmal eintragen, „Alles auswählen“ beim Equipment',
        ],
        "Darstellung": [
            'Mehr Abstand in allen Fenstern und Menüs, Überschriften kleben nicht mehr am Kasten darunter',
            'Große Fenster scrollen auf kleinen Bildschirmen, die Knöpfe unten bleiben immer sichtbar',
        ],
        "Hilfe": [
            'Kleines i mit kurzer Erklärung an vielen Stellen (abschaltbar)',
            'Steuer-Wiki: Reverse Charge, Firmenkunden in der EU, Investitionsfreibetrag, private Geräte einlegen',
        ],
        "Fehler behoben": [
            'Rechnungssumme: gerundet wird jetzt jede Zeile einzeln, damit die Zeilen die Summe ergeben. Fertige Rechnungen behalten ihren Betrag',
            'Korrigierte Rechnungen: die Zahlung zieht immer mit, auch Bargeld',
            'Rückgaben und Preisnachlässe bei Geräten und Ausgaben werden richtig zugeordnet',
            'Verkauftes oder kaputtes Equipment: Restwert und Abschreibung im richtigen Jahr',
            'Zwei gleiche Umsätze am selben Tag werden beide importiert',
            'Zahlungsabgleich: nur noch eindeutige Treffer gelten als sicher',
            'Monatliche Buchungen am 31. bleiben am Monatsende',
            'Kilometergeld endet bei 30.000 km im Jahr; PayPal-Gebühren werden vorgeschlagen; Versicherungsersatz zählt nicht zur Kleinunternehmer-Grenze',
            'Rechnungspositionen verschieben: Die Zeile ging dabei verloren',
            'PDF-Import: Kundennummer oder Überschrift wurde manchmal als Rechnungsnummer genommen',
        ],
    }),
    ("0.17.1", "Dezember 2026", "Einstellungen aufgeräumt, eigene Auswahllisten, Mail-Anhang", {
        "Einstellungen": [
            'Neu geordnet: Firma, Darstellung & Anpassen, Buchhaltung & Texte (mit Buchhaltung, Rechnungen, Angebote, Mail, Aufträge), Sicherung, Passwörter, Versionen',
            'Eine Leiste unten für alles: Übernehmen (speichern und bleiben), Speichern (speichern und zurück), Abbrechen (verwerfen und zurück). Beim Verlassen mit ungespeicherten Änderungen fragt Quittly nach',
            'Auswahllisten an einem Ort: Auftrags-Status, Auftragsarten, Packlisten, Einheiten, Zahlungsarten, Equipment-Gruppen, Anreden und Rechtsformen selbst festlegen. Auch direkt im Dropdown über „Anpassen …“',
            'Eigene Zahlungsarten wie PayPal oder Kreditkarte: Du legst fest, ob sie zum Bankkonto oder zur Kassa zählen',
        ],
        "Mail": [
            'Mail im Browser: Quittly versucht, das PDF selbst an die Mail zu hängen, und prüft, ob es wirklich drin ist („PDF ist angehängt“ oder „PDF ist noch nicht angehängt“). Klickst du ohne PDF auf „Senden“, kommt eine Rückfrage',
        ],
        "Fehler behoben": [
            '„Format ändern …“ bei den Rechnungs- und Angebotsnummern in den Einstellungen hat einen Fehler gemeldet',
            'Equipment: Rechtsklick auf die Spaltenüberschrift → „Spaltenbreiten passend machen“ hat einen Fehler gemeldet',
            'Equipment-Gruppen und Auftrags-Status umbenennen: Geräte bzw. Aufträge ziehen immer richtig mit, auch beim Tauschen von zwei Namen',
        ],
    }),
    ("0.17.0", "Dezember 2026", "Steuer-Wiki, Handy-Belege, Garantie und bessere Rechnungsnummern", {
        "Neu": [
            'Steuer-Wiki (Menü → Ablage): die wichtigsten Steuerregeln für Kleinunternehmer in Österreich, kurz erklärt, mit Beispiel, Gesetzesstelle, Links zu offiziellen Seiten und „So rechnet Quittly“. Mit Suchfeld (z. B. „gwg“), funktioniert ohne Internet',
            'Handy-Belege: einmal einen Ordner in einer beliebigen Cloud wählen (Einstellungen → Buchhaltung oder Importieren …). Am Handy hineinscannen, Quittly meldet „neue Handy-Belege“ in der Übersicht. Beleg ansehen, neue Buchung anlegen oder an eine bestehende hängen, auch mehrere Seiten zusammen. PDFs und Bilder, iPhone-Fotos (HEIC) werden in JPG umgewandelt. Erledigte Originale wandern in „Erledigt“ oder in den Papierkorb',
            'Garantie beim Equipment: „Garantie bis“ mit Schnellwahl 1, 2, 3 oder 5 Jahre ab Kauf, eigene Spalte, Filter „Noch Garantie“ und Hinweis in der Übersicht 30 Tage vor Ablauf',
            'Kontostand abgleichen: Klick auf den Kontostand in den Buchungen, echten Kontostand eingeben, Quittly rechnet das Startkapital aus. Stimmt es später nicht mehr, siehst du den Unterschied. Zählt nie als Einnahme',
        ],
        "Rechnungen & Angebote": [
            'Voraussichtliche Rechnungsnummer: sichtbar im Rechnungsfenster, in der Vorschau (grau) und in der Liste. Fix wird sie erst beim Fertigstellen',
            'Nummernformat zum Zusammenklicken (Einstellungen → Rechnungen & Texte oder Klick auf die Nummer): Text, Jahr, Trennzeichen, Stellen, nächste Nummer, mit Vorschau. Bestehende Nummern ändern sich nie',
            '„Fällig am“ ist jetzt abschaltbar: Dann steht „sofort fällig“ auf der Rechnung und sie wird nicht von selbst „Überfällig“. Pro Vorlage voreinstellbar',
            'Zahlungstext direkt in der Rechnung änderbar, ohne die Vorlage anzufassen',
            'Fertige Rechnungen aus Quittly lassen sich nicht mehr ändern oder löschen, nur stornieren oder korrigieren. Importierte Rechnungen kannst du weiterhin berichtigen und löschen',
        ],
        "Fehler behoben": [
            'Rückfragen mit eigenen Knöpfen haben nicht reagiert: Löschen, Stornieren und „Festschreiben“ aus der Rechnungsliste, „Datenordner wechseln“ und „Anzeigen“ nach dem Speichern eines Auftrags',
            'Mac: Das Update nimmt nie mehr die Datei für den falschen Chip. Ein Mac mit Apple-Chip, auf dem gerade die Intel-Version läuft, wechselt beim nächsten Update zurück',
            'PDF-Vorschau: Bei bestimmten Fenstergrößen konnte das Programm hängen bleiben, weil der Rollbalken endlos ein- und ausgeblendet wurde',
            'Dunkles Design: leere Kästchen sind jetzt sichtbar; Plus und Minus bei der Vorschau sind wieder da',
            'Zahlungsziel 0 Tage: Auf der Rechnung stand trotzdem „7 Tage“. Der Text richtet sich jetzt immer nach dem eingestellten Datum',
            'Duplizierte Rechnungen bekommen wieder das richtige Zahlungsziel statt „heute“',
            'GWG-Grenze: Es zählt der volle Preis eines Geräts, auch wenn du wegen Privatnutzung nur einen Teil absetzt',
            'Kleinunternehmer-Grenze: Verkäufe von eigenem Equipment zählen nicht mehr mit',
            'E1a-Export: Vergleich mit der Pauschalierung berücksichtigt die Höchstbeträge',
        ],
        "Lizenz": [
            'Quittly ist jetzt Open Source unter der GNU General Public License 3.0. Hinweise und Grenzen des Programms stehen im Steuer-Wiki unter „Was Quittly nicht kann“',
        ],
    }),
    ("0.16.3", "Dezember 2026", "Browser-Tabs, zuklappbare Leiste und E-Mails im Browser", {
        "Mail & Browser": [
            'E-Mails ohne Mailprogramm: Rechnungen, Angebote, Mahnungen und Nachrichten an Kontakte lassen sich im Browser rechts öffnen – bei Outlook und Gmail mit Empfänger, Betreff und Text. Das PDF liegt bereit: „Anfügen“ klicken oder hineinziehen. Auswahl im E-Mail-Fenster oder unter Einstellungen → Rechnungen & Texte',
            'Neue Tabs in der Leiste rechts: „+“ oder Strg+T, mit Adresszeile (auch zum Suchen); Strg+W schließt. Links lassen sich mit Strg+Klick, mittlerer Maustaste oder Rechtsklick in einem neuen Tab öffnen',
            'Deine Postfächer bleiben links als feste Tabs; hinzufügen und entfernen über „⋯“',
            'Leiste auf- und zuklappen: Klick auf den schmalen Streifen am linken Rand oder Strg+M – geöffnete Seiten bleiben erhalten',
        ],
        "Fehler behoben": [
            'Meldung „MailPage object has no attribute view“: Anmeldefenster und Links, die ein neues Fenster öffnen, funktionieren wieder',
            'Das Hauptfenster lässt sich jetzt deutlich schmäler machen und passt mit offener Leiste auf kleinere Bildschirme',
        ],
    }),
    ("0.16.2", "Dezember 2026", "Neues Gesicht, Kundenakte, Auftragskalender und Nachkalkulation", {
        "Aussehen & Bedienung": [
            'Neues Programm-Icon: der Adler – Icon und Schriftzug „Quittly“ nehmen im Programm die Farbe deines Farbschemas an',
            'Alle Emojis durch einheitliche Linien-Icons ersetzt (Knöpfe, Menüs, Listen, Hinweise)',
            'Ein Fenster für „Exportieren & Abschluss“: Einnahmen-Ausgaben-Rechnung, E1a, Paket für die Steuerberatung, nur Belege oder Jahresabschluss – jeweils mit frei wählbarem Zeitraum',
        ],
        "Neu": [
            'Kundenakte: Ein Kontakt öffnet jetzt mit der Übersicht – Umsatz gesamt und im Jahr, offener Betrag, Aufträge, Angebote & Rechnungen (Lieferanten: Ausgaben). Der Reiter „Stammdaten“ enthält das bisherige Formular',
            'Aufträge mit Kalenderansicht: Termine in der Farbe des Status, Liefertermine gestrichelt; Doppelklick öffnet den Auftrag bzw. legt am freien Tag einen neuen an',
            'Nachkalkulation: eine Kalkulation mit einem Auftrag vergleichen – geplante gegen tatsächliche Stunden, Kilometer, Ausgaben, Preis und Stundenlohn',
            'Übersicht: SVS-Grenze (Versicherungsgrenze für Neue Selbständige ohne Gewerbeschein) neben der Kleinunternehmer-Grenze; der Betrag ist unter Einstellungen → Buchhaltung einstellbar, ausblenden über „Anpassen“',
            'Verkauftes Equipment: Knopf „Einnahme anlegen …“ bucht den Verkaufspreis (KZ 9060)',
        ],
        "Buchungen & Export": [
            'Doppelte Buchungen: Steht ein Abo (oder ein Equipment-Verkauf) schon in Quittly und kommt dieselbe Zahlung über den Bankimport, schlägt Quittly vor, beide zusammenzuführen – Kategorie, Belege und Auftrag bleiben erhalten',
            'Paket für die Steuerberatung und Excel-Export enthalten jetzt auch Equipment (mit Abschreibung) und Fahrtenbuch',
            'km-Satz für Kunden nur noch an einer Stelle: Kalkulation & Produkte → Grunddaten',
            'Alle E-Mails (Rechnungen, Kontakte, Galerie, Fragebogen, Auftragsmappe) öffnen sich auf demselben Weg im Mailprogramm; an Kontakte gleich mit Anrede und Name',
        ],
        "Fehler behoben": [
            'Offene Rechnungen in der Übersicht: Teilzahlungen werden abgezogen',
            'Beschädigte Sicherungen werden vor dem Wiederherstellen erkannt und nicht mehr eingespielt',
            'Hinweis zur 55.000-€-Grenze berücksichtigt die 10-%-Toleranz im laufenden Jahr',
            'Der Jahresabschluss prüft auch im Privatmodus nur betriebliche Buchungen',
        ],
    }),
    ("0.16.1", "Dezember 2026", "Aufgeräumt: klarer Aufbau, neue Kalkulation, Fehler behoben", {
        "Aussehen & Bedienung": [
            'Menü nach Arbeitsablauf: Arbeit (Übersicht, Aufträge, Angebote & Rechnungen, Kontakte), Geld (Buchungen, Fahrtenbuch, Equipment), Preise (Kalkulation & Produkte), Ablage (Dokumente)',
            'Jeder Bereich gleich aufgebaut: ein Knopf „+ Neu“, daneben Filter und Suche – alle anderen Aktionen im Rechtsklick (bei mehreren markierten Zeilen nur das, was für mehrere geht)',
            'Import-Knöpfe in den Bereichen entfernt – importiert wird über „Importieren …“ unten links (oder Datei ins Fenster ziehen)',
            'Neues Datumsfeld überall: frei tippen (3.5. · 030525 · 3.5.25), h = heute, g = gestern, ↑/↓ = ±1 Tag, Kalender-Knopf; Ungültiges wird rot markiert statt still verworfen',
        ],
        "Rechnungen & Angebote": [
            'Bereich „Angebote & Rechnungen“ mit Unterreitern Übersicht und Vorlagen (Vorlagen-Editor direkt eingebaut)',
            'Rechtsklick: Öffnen, PDF, E-Mail, Angebot → Rechnung, als bezahlt markieren, Mahnung, Korrigieren, Duplizieren, als wiederkehrende Rechnung einrichten, Status setzen, Löschen',
        ],
        "Buchungen & Bank": [
            '„Zahlungen abgleichen“ und „Wiederkehrend“ sind jetzt im Rechtsklick; passende Rechnungen stehen als Vorschlag direkt in der Zeile',
            'Rechtsklick: Kategorie setzen, privat/betrieblich, Regel erstellen, Belege, Auftrag/Kontakt öffnen – auch für mehrere Buchungen',
        ],
        "Neu: Kalkulation & Produkte": [
            'Grunddaten: Stundensätze pro Tätigkeit, Equipment-Abnutzung pro Einsatz (Werte aus dem Equipment), Fixkosten pro Jahr (Vorschlag aus den Buchungen), Aufschlag, Mindest-Stundensatz',
            'Kalkulation aus Bausteinen: Leistungen, Equipment anhaken, Material, Fahrt – mit Selbstkosten, Preis und effektivem Stundenlohn',
            'Aus einer Kalkulation direkt ein Produkt, ein Angebot oder eine Rechnung machen (pauschal, vereinfacht oder detailliert)',
        ],
        "Aufträge": [
            'Der Kalkulations-Reiter im Auftrag ist weg – Kalkulieren geht jetzt zentral unter Kalkulation & Produkte',
            'Timer: Tätigkeit wählbar (optional) – die Zeit wird mit dem Stundensatz aus den Grunddaten bewertet („Wert der Arbeit“); offene Stunden kommen mit dem richtigen Satz auf die Rechnung',
            'Branchen-Felder stehen jetzt bei „Ablauf & Wünsche“ statt in einem eigenen Reiter',
            'Rechtsklick in der Auftragsliste: + Angebot, + Rechnung, Ordner, Kunde, Status setzen, Löschen',
        ],
        "Fehler behoben": [
            'Timer: „Pause“ setzt die Anzeige nicht mehr auf 0 zurück',
            'Kein Fehler „Cannot operate on a closed database“ mehr beim Schließen',
            'Datum ließ sich manchmal nicht verstellen (Tastatur/Kalender reagierten nicht)',
            'Mail-Leiste: Microsoft-/Outlook-Anmeldung („contextID … matching cookie“) – Anmelde-Fenster öffnen jetzt im selben Profil; neu: „Anmeldung zurücksetzen“',
        ],
    }),
    ("0.16.0", "Dezember 2026", "Mehr Freiheit, Kalkulation, Zeiterfassung und Privatmodus", {
        "Rechnungen & Angebote": [
            'Angebote bleiben immer bearbeitbar – beim Speichern wird das PDF neu erstellt, die alte Fassung bleibt als „…_v1.pdf“',
            'Fertige Rechnungen: „Trotzdem bearbeiten …“ (alte PDF-Fassung wird aufgehoben; „Korrigieren“ bleibt der saubere Weg)',
            'Entwürfe als PDF exportieren oder mailen – mit Wasserzeichen „ENTWURF“, ohne Nummer',
            'Als bezahlt markieren auch ohne Buchung (z. B. schon anders gebucht)',
            'Angebot → Rechnung behält den Auftrag und zieht fertige Anzahlungen automatisch ab',
            'Nichts wird doppelt verrechnet: Verlängerung, Miete und Fahrten, die schon auf einer Rechnung des Auftrags stehen, werden nicht nochmal übernommen',
            'Zahlungsziel pro Kunde (beim Kontakt) – Fälligkeit stellt sich automatisch ein',
            'Positionen per Ziehen mit der Maus umsortieren',
            'Neue Spalte „Auftrag“ in der Rechnungsliste, Summenzeile (Rechnungen, davon offen, Angebote)',
        ],
        "Aufträge": [
            'Ein gemeinsames „+ Rechnung ▾“: alles aus dem Auftrag, Anzahlung, Schlussrechnung, nur Verlängerung oder leer',
            '„Noch offen“ im Auftrag stimmt jetzt (ohne Entwürfe, mit Teilzahlungen)',
            'Status-Vorschläge mit einem Klick (z. B. „Angebot angenommen – Auftrag auf Gebucht setzen?“) – nie automatisch',
            'Neuer Reiter „Kalkulation“: Zeit, Material, Fahrt, Miete und interne Posten; Übernahme ins Angebot/in die Rechnung als Pauschale, vereinfacht oder detailliert – interne Posten sieht der Kunde nie',
            'Neuer Reiter „Zeiten“: Timer mit Start/Pause/Stopp, läuft weiter wenn das Fenster zu ist (unten rechts), Zeiten nachtragen und bearbeiten, offene Stunden auf die Rechnung, Vergleich mit der Kalkulation und tatsächlicher Stundenlohn',
            'Warnung, wenn am selben Tag schon ein Auftrag ist; Ort-Vorschläge aus früheren Aufträgen; Ansprechpartner vom Kunden mit einem Klick',
            'Eigene Felder je Branche (z. B. DJ: Gästeanzahl, Moderation; Handwerk: Baustelle, Material) – auch in der Auftragsmappe',
        ],
        "Buchungen & Bank": [
            'Steuerjahr abweichend vom Zahlungsdatum (mit Hinweis zur 15-Tage-Regel am Jahreswechsel) und Leistungsdatum',
            'Übersicht umschaltbar: nach Zahlungsdatum (Steuer) oder nach Leistungsdatum',
            'Vorschläge mit einem Klick: Kategorie wie zuletzt beim Kontakt, passender Auftrag, Beschreibung ergänzen',
            'Buchungen mit 0 € möglich; Belege einfach ins Buchungsfenster ziehen',
            'Rechnung (Zeile oder eigene Rechnungs-PDF) auf eine Buchung ziehen = Zahlung zuordnen',
        ],
        "Fahrtenbuch & Karte": [
            'Fahrt: „Aus Auftrag übernehmen“, letzte Ziele mit einem Klick, Rückfahrt anlegen, Ziel-Vervollständigung',
            'Nur noch die Kilometer sind Pflicht (Zweck kann später ergänzt werden)',
            'Beide km-Sätze nebeneinander in den Einstellungen: deiner (Steuer) und der für Kunden (Rechnung)',
        ],
        "Kontakte": [
            'Warnung bei möglichen Duplikaten (gleicher Name, Firma oder E-Mail), Ort aus der Postleitzahl',
        ],
        "Filter & Listen": [
            'Filter in Buchungen, Rechnungen, Aufträgen und Fahrtenbuch: Monat, Quartal, eigener Zeitraum, Kunde/Kontakt, Status, Kategorie – mit Summen',
            '„nach Monaten“ gruppiert jede Liste mit Zwischensummen',
            'Das Jahr oben links gilt jetzt in allen Listen',
            'Doppelklick auf Verknüpftes öffnet es direkt (Kunde, Auftrag, Rechnung in Buchungen, Rechnungen, Fahrten und Aufträgen)',
            'Drag & Drop: Buchungen, Fahrten und Rechnungen auf einen Auftrag ziehen (beim Ziehen über das Menü links springt Quittly hin), Dateien auf einen Auftrag = in dessen Ordner, Belege aufs Equipment, Kontoauszug ins Fenster = Import',
        ],
        "Neu: Privatmodus ": [
            'Klick aufs Logo (oder Strg+Umschalt+P): private Einnahmen/Ausgaben, Fahrten und Aufträge werden mitgezeigt – alle Summen inkl. Kleinunternehmer-Grenze sind dann Privat + Unternehmen',
            'Private Einträge kommen nie in Gewinn-/Verlustrechnung, E1a oder andere Steuer-Exporte; Rechnungen und Bankimport sind immer Unternehmen',
        ],
        "Neu: Produkte & Preise": [
            'Bereich „Produkte & Preise“ mit Kalkulations-Vorlagen und Stundensatz-Rechner (was du mindestens verlangen solltest)',
        ],
        "Vorschau": [
            'Vorschau für fast alle Dateien: PDF, Bilder, RAW (eingebettetes Vorschaubild von Canon, Nikon, Sony, Fuji …), Excel, CSV, Word, PowerPoint (Text), Textdateien und Videos',
            'Zoom in jeder Vorschau: Strg + / Strg − / Strg 0, Strg + Mausrad oder Knöpfe – wird pro Bereich gemerkt; Bild mit der Maus verschieben',
        ],
        "Neu: Mail & Passwörter": [
            'Mail-Seitenleiste (Knopf „Mail“ oder Strg+M): Webmail (Outlook, GMX, web.de, deine Domain …) rechts neben Quittly, mehrere Postfächer, angemeldet bleiben; Anhänge landen in einer Liste und lassen sich auf Buchungen/Aufträge ziehen (Gmail blockiert meist)',
            'Passwort-Tresor (Einstellungen → Passwörter): verschlüsselt mit Master-Passwort, sperrt sich selbst, kopierte Passwörter werden nach 30 Sekunden gelöscht',
        ],
        "Aussehen & Bedienung": [
            'Branchen-Theme: mehr Branchen (Musiker/Band, Handwerk, Grafik & Design), Symbole im Menü passend zur Branche, Felder anderer Branchen zuschaltbar',
            'Versionsverlauf zum Aufklappen, nach Themen sortiert',
            'Update-Fehler verständlich erklärt (z. B. keine Verbindung zu GitHub); die automatische Suche meldet sich bei Verbindungsproblemen gar nicht',
            'Neue Tastenkürzel: Strg+M (Mail), Strg+Umschalt+P (Privatmodus), Strg +/−/0 (Zoom)',
        ],
    }),
    ("0.15.2", "Dezember 2026", "Automatische Updates", [
        'Automatische Updates: Quittly sucht beim Start (einmal am Tag) nach einer neuen Version und installiert sie auf Wunsch mit einem Klick',
        'Einstellungen → Versionen: „Jetzt nach Updates suchen“, automatische Suche ein/aus, Versionen überspringen (und wieder anbieten)',
        'Neue Versionen werden automatisch auf GitHub gebaut (Windows-Installer, Mac für Apple-Chip und Intel) – kein eigenes Bauen mehr nötig',
    ]),
    ("0.15.1", "Dezember 2026", "Sammelzahlungen, Tastenkürzel und mehr Tempo", [
        'Eine Zahlung für mehrere Rechnungen: Buchungen → Mehr ▾ → „Rechnungen zuordnen …“ – Betrag verteilen, auch Teilzahlungen; die Buchung bleibt eine Buchung wie am Kontoauszug',
        'Rechnung auf „Bezahlt“: neuer Knopf „Sammelzahlung / Teilzahlung …“; Rechnungsliste zeigt „teilw. – offen …“, Mahnungen ziehen Bezahltes ab',
        'Bankimport/Abgleich erkennt Sammelzahlungen (mehrere Rechnungsnummern im Verwendungszweck oder passende Summe beim selben Kunden)',
        'Kontakt löschen, der noch verwendet wird: auf anderen Kontakt übertragen (Duplikate zusammenführen, fehlende Angaben übernehmen) oder ohne Kontakt lassen (Buchungen werden markiert, Hinweis in der Übersicht)',
        'Neuer Einstellungs-Reiter „Tastenkürzel“: alle Kürzel beschrieben und frei änderbar (Strg+N neu, Strg+F suchen, Strg+K überall suchen, Entf löschen, Strg+1…9 Bereiche, Strg+S speichern …)',
        'Überall suchen (Strg+K): Kunden, Aufträge, Rechnungen und Buchungen in einem Suchfeld – Enter öffnet',
        'Beleg (PDF/Foto) einfach auf eine Buchungszeile ziehen – wird angehängt',
        'Schneller: Buchungsliste baut sich bei vielen Buchungen ein Vielfaches schneller auf (Kategorie-Auswahl erst beim Anklicken), Programmstart 1–2 s schneller (Karte lädt erst bei Bedarf), Zahlungsvorschläge werden zwischengespeichert, Datenbank-Indizes',
    ]),
    ("0.15", "Dezember 2026", "Karten, Location-Fotos und Feinschliff", [
        'Karte beim Kunden: Knopf neben der Adresse – Pin auf der Karte, Entfernung und Fahrzeit von deiner Startadresse, „+ Fahrt anlegen“ und „In Google Maps öffnen“',
        'Karte im Auftrag neben „Ort“ (ohne Ort: Kundenadresse); „+ Fahrt anlegen“ verknüpft die Fahrt gleich mit dem Auftrag',
        'Karten laden nur auf Knopfdruck und haben jetzt abgerundete Ecken',
        'Auftrag: Häkchen „= Kundenadresse“ beim Ort – übernimmt die Adresse des Kunden automatisch',
        'Location & Technik: Fotos der Location (hineinziehen, Doppelklick öffnet groß), optional in der Auftragsmappe',
        'Galerie-Link mit Passwort (sichtbar), „Kopieren“ und „An Kunden …“ mit fertigem E-Mail-Text',
        'Umbenennen: im Reiter „Verknüpft“ (Rechtsklick oder F2) – Ordner, Dateien, Rechnungs-Betreff, Buchung, Fahrt – und Aufträge per Rechtsklick in der Liste',
        'Gespeicherter Auftrag nicht in der Liste (z. B. Status „Fertig“ unter „Aktive Aufträge“)? Quittly sagt jetzt warum und springt auf Wunsch hin',
        'Sortieren nach Zahlen und Beträgen in allen Tabellen richtig (11 vor 100, 1.234,56 € nach Wert, Datum chronologisch)',
        'Fahrtenbuch: Adresssuche zuerst in Österreich, Knopf „Kundenadresse“, Warnung bei ungewöhnlich weiten Routen, Kartenkacheln über Quittly (mit Zwischenspeicher)',
        'Mac: App-Icon im Dock nach Apple-Vorgabe (nicht mehr größer als andere Programme)',
    ]),
    ("0.14", "Dezember 2026", "Aufträge rundum: Verknüpft, Auftragsmappe, Karte im Fahrtenbuch", [
        'Fahrtenbuch mit Karte: Adresse A und B eingeben → „Route berechnen“ zeigt die Strecke auf einer modernen Karte und übernimmt die km (OpenStreetMap, kein Account nötig); km bleiben immer von Hand änderbar',
        'Aufträge: ein gemeinsamer Reiter „Verknüpft“ – Ordner, Angebote & Rechnungen, Einnahmen & Ausgaben und Fahrten in einem Baum, rechts mit Vorschau',
        'Vorschau von Rechnungen und Angeboten (auch Entwürfe) und von Belegen direkt im Auftrag',
        'Auswertung jetzt kompakt neben den Notizen (eigener Reiter entfällt)',
        'Auftragsmappe: alle Infos zum Auftrag als ein PDF – Bereiche per Häkchen wählbar (wird gemerkt), danach öffnen, per E-Mail senden oder teilen (WhatsApp, Smartphone-Link …)',
        'Rechnungen aus Aufträgen werden vorbefüllt: offene Fahrten, Mietmaterial (mit Aufschlag) und Verlängerung – abschaltbar unter Einstellungen → Rechnungen & Texte',
        'Rechnung: „+ Aus Fahrtenbuch“ übernimmt Fahrten als Position (km-Satz für Kunden einstellbar); Fahrten werden als „verrechnet“ markiert',
        'Optik: Beschriftungen stoßen nicht mehr an Eingabefelder; breitere Spalten bei Kategorien und Regeln',
    ]),
    ("0.13", "Dezember 2026", "Equipment als Ordnerbaum", [
        "Equipment in Ordnern wie bei E-Mails – mit Unterordnern, auf- und zuklappbar",
        "Geräte per Drag & Drop in Ordner ziehen, Ordner ineinander ziehen; Rechtsklick: neuer Ordner, umbenennen, "
        "löschen, verschieben",
        "Summen (Anzahl, Anschaffung, Restwert) je Ordner inkl. Unterordner",
        "Auswahllisten: „Vorschläge ▾“ für jede Branche, mit Rückmeldung",
        "build.bat baut außerhalb von OneDrive (behebt den Fehler beim Installieren der Pakete)",
    ]),
    ("0.12", "Dezember 2026", "Steuer-Export, wiederkehrende Buchungen und mehr Ordnung", [
        "Export: Einnahmen-Ausgaben-Rechnung für einen frei wählbaren Zeitraum (Jahr, Quartal, Monat, eigener)",
        "Export: Ausfüllhilfe für die Steuererklärung (E1a) – Beträge je Kennzahl für FinanzOnline",
        "Export: Paket für die Steuerberatung (ZIP mit Excel, PDF, E1a-Hilfe, allen Belegen und Rechnungen)",
        "QR-Code zum Bezahlen auf Rechnungen (optional, Häkchen in der Vorlage)",
        "Belegerkennung: Betrag, Datum und Händler werden aus PDF-Belegen vorgeschlagen",
        "Wiederkehrende Buchungen und Rechnungen (monatlich, vierteljährlich, jährlich …)",
        "Equipment in eigenen Gruppen (z. B. Kamera, Objektive) mit Summen",
        "Kontakte: Umschalter Person / Organisation, Rechtsform (auch bei den eigenen Firmendaten)",
        "Kundennummern sind eindeutig – doppelte werden angezeigt und verhindert",
        "sevdesk-Import: Kundennummern 1:1, erkennt schon vorhandene Buchungen aus dem Bankimport (mit Rückfrage)",
        "Rechnungsimport: neue Produkte sind vorausgewählt, Abfrage auch beim sevdesk-Import",
        "Fertige Rechnungen löschen möglich – mit deutlicher Warnung (oder stattdessen stornieren)",
        "Alle Tabellen: Rechtsklick auf die Spaltenüberschrift → Standard-Sortierung, Spalten ein-/ausblenden",
        "Symbole im Menü änderbar (Einstellungen → Aussehen)",
        "Allgemeinere Texte und Kategorien; E1a-Kennzahl für Reparaturen korrigiert (9230 statt 9150)",
    ]),
    ("0.11", "Dezember 2026", "Für jede Branche – und für DJs", [
        "Auswahllisten selbst anpassen: unten im Dropdown „Anpassen …“ (Auftragsart, Einheiten)",
        "Branche wählbar (Fotograf, DJ, Videograf, Sonstiges) – Listen, Packlisten und Fragebogen passen sich an",
        "Packlisten-Vorlagen: laden, als Vorlage speichern, bearbeiten",
        "Auftrag: neuer Reiter „Ablauf & Wünsche“ mit Ablaufplan (auch als PDF) und Kundenwünschen",
        "Fragebogen für Kunden per E-Mail (Fragen frei anpassbar)",
        "Auftrag: neuer Reiter „Location & Technik“ (Strom, Zufahrt, Lautstärke, Sperrstunde) mit Verleihliste",
        "Zeiten pro Auftrag (Aufbau, Beginn, Ende, Abbau) und Verlängerungsstunden – mit einem Klick auf die Rechnung",
        "Anzahlungsrechnung und Schlussrechnung (zieht die Anzahlung automatisch ab)",
        "Vertrag / AGB mit Stornobedingungen wird ans Angebot angehängt",
        "Versionsverlauf in den Einstellungen",
    ]),
    ("0.10", "Dezember 2026", "Aufgeräumter Aufbau", [
        "Menü in Gruppen: Arbeit · Buchhaltung · Ablage",
        "Ein Reiter „Buchungen“ statt „Bankkonto & Kassa“ und „Einnahmen & Ausgaben“ – mit Kennzahlen und Filtern",
        "Ein Knopf „Importieren …“ für alles – Quittly erkennt die Datei selbst",
        "Einheitliche Fenster für Buchung, Rechnung und Auftrag; moderne Reiter in der Farbe des Bereichs",
        "Auftrag: „Verknüpfte Ordner“ mit ausklappbarem Ordnerbaum, Unterordnern und Bildvorschau",
        "Ordnersymbol in der Auftragsliste öffnet den Ordner direkt",
        "Einstellungen zusammengefasst: „Rechnungen & Texte“ und „Buchhaltung“",
    ]),
    ("0.9", "Dezember 2026", "Entwürfe, Dunkelmodus und Umstieg von sevdesk", [
        "Rechnungen und Angebote als Entwurf speichern, „Fertigstellen & senden“ vergibt die Nummer",
        "Entwürfe sind in der Auftragsliste sichtbar",
        "Vorlagen mit Farbschema („Wie Programm“, „Aus Logo“, eigene Farbe)",
        "Dunkelmodus (Hell / Dunkel / Wie System)",
        "Dokumente: Belege und Rechnungen mit Vorschau und Buchungs-Infos, geschützt vor versehentlichem Löschen",
        "Import-Assistent für den sevdesk-Export (DATEV-ZIP)",
    ]),
    ("0.8", "Dezember 2026", "Aufträge, E-Mail-Vorlagen und Mac", [
        "Neuer Reiter „Aufträge“: Kunde, Termin, Ort, Status, Liefertermin, Packliste, Gewinn pro Auftrag",
        "Angebote und Rechnungen direkt aus dem Auftrag erstellen, Kalendereintrag (.ics)",
        "Eigene Auftrags-Status mit Farben",
        "Foto-Ordner mit Aufträgen und Rechnungen verknüpfen",
        "Beim Rechnungsimport neue Kontakte vorschlagen",
        "Einstellungen → E-Mail: Texte für Rechnung, Angebot und Mahnung mit Platzhaltern",
        "Übersicht mit Kennzahlen, Aufgaben, nächsten Aufträgen und Top-Kunden (wählbar)",
        "Version für macOS",
    ]),
    ("0.7", "Dezember 2026", "Sicherung, Installer und Feinschliff", [
        "Sicherung als komplette ZIP-Datei mit allem – auf einem neuen PC läuft alles wie vorher",
        "Automatisch beim Schließen und Start, 3 letzte + eine pro Monat in Jahresordnern",
        "Wiederherstellen aus einer gewählten ZIP-Datei",
        "Speichern-Knopf und Strg+S",
        "Installer mit Desktop-Symbol",
        "Moderne Dropdowns und Scrollbalken, eigene Farben pro Bereich, 6 Rechnungs-Gestaltungen",
    ]),
    ("0.5", "Dezember 2026", "Bankkonto als Zentrale und Dokumente", [
        "Bankkonto & Kassa ist die Zentrale – Einnahmen und Ausgaben sind Ansichten davon",
        "Dokumente: eigene Ablage mit Ordnern, Drag & Drop, Vorschau, Papierkorb",
        "Storno-Kategorien und Stornorechnungen mit Abgleich",
        "Rechnungsimport auch für fremde Layouts",
        "Logo und Icon werden automatisch zugeschnitten",
    ]),
    ("0.4", "November 2026", "Quittly", [
        "Neuer Name Quittly mit eigenem Logo und Icon",
        "Kategorie-Regeln (z. B. „ADOBE“ → Abos)",
        "Mahnungen: Zahlungserinnerung, 1. und 2. Mahnung",
        "Fahrtenbuch mit Kilometergeld",
        "Jahresabschluss mit Checkliste und Archiv",
        "Ersteinrichtung für neue Nutzer",
    ]),
    ("0.3", "November 2026", "Neues Design und Zahlungsabgleich", [
        "Neues Design mit Seitenleiste",
        "Zahlungsabgleich: Rechnungen werden mit dem Bankumsatz verknüpft",
        "Equipment mit GWG und automatischer Abschreibung (AfA)",
        "Vorlagen für Rechnungen und Angebote mit Live-Vorschau",
        "Korrigieren: Storno + bearbeitbare Kopie",
    ]),
    ("0.2", "November 2026", "Rechnungen und Import", [
        "Live-Vorschau, Preisart pro Position, PDF und E-Mail",
        "Bestehende Rechnungen aus sevdesk-PDFs importieren",
        "Produkte, Excel-Vorlage, Bankimport als JSON (George)",
    ]),
    ("0.1", "Oktober 2026", "Der Anfang", [
        "Einnahmen und Ausgaben mit Belegen",
        "Rechnungen und Angebote im eigenen Layout",
        "Kontakte, Excel- und PDF-Export, Sicherung",
    ]),
]


GRUPPEN = [  # (Überbegriff, Stichwörter) – ordnet Einträge älterer Versionen automatisch ein
    ("Rechnungen & Angebote", ("rechnung", "angebot", "mahnung", "storno", "qr", "vorlage", "nummer", "anzahlung",
                               "schlussrechnung", "zahlungsziel")),
    ("Buchungen & Bank", ("buchung", "bank", "kontoauszug", "abgleich", "zahlung", "beleg", "kategorie", "regel",
                          "sevdesk", "afa", "wiederkehrend", "privatanteil")),
    ("Aufträge", ("auftrag", "aufträge", "packliste", "ablauf", "location", "galerie", "auftragsmappe", "verknüpft",
                  "kalkulation", "timer")),
    ("Fahrtenbuch & Karte", ("fahrt", "karte", "route", "km")),
    ("Kontakte", ("kontakt", "kunde", "kundennummer", "lieferant")),
    ("Equipment", ("equipment", "gerät", "ausrüstung")),
    ("Export & Steuer", ("export", "e1a", "eür", "steuer", "kleinunternehmer", "einnahmen-ausgaben")),
    ("Sicherung & Updates", ("sicherung", "backup", "update", "github", "mac", "windows", "installer", "build")),
    ("Aussehen & Bedienung", ("farbe", "design", "dunkel", "symbol", "icon", "logo", "tastenkürzel", "suche", "sortier",
                              "spalte", "drag", "ziehen", "schneller", "optik", "beschriftung", "liste")),
]


def gruppiert(punkte):
    """Einträge einer Version → [(Überbegriff, [Punkte])]. Akzeptiert schon gruppierte dicts."""
    if isinstance(punkte, dict):
        return [(k, v) for k, v in punkte.items()]
    out = {}
    for p in punkte:
        low = p.lower()
        grp = next((g for g, keys in GRUPPEN if any(k in low for k in keys)), "Sonstiges")
        out.setdefault(grp, []).append(p)
    order = [g for g, _ in GRUPPEN] + ["Sonstiges"]
    return [(g, out[g]) for g in order if g in out]


def changelog_html(open_versions=None):
    """Versionen zum Aufklappen (Link „toggle:<version>“), Neuerungen nach Überbegriffen."""
    from . import theme as T
    acc = T.accent()
    muted = T.d("#6b7280")
    text = T.d("#1f2937")
    line = T.d("#e5e7eb")
    if open_versions is None:
        open_versions = {VERSIONEN[0][0]}
    parts = [f"<div style='color:{text}'><h2 style='margin:0 0 4px 0'>Versionsverlauf</h2>"
             f"<p style='color:{muted};margin-top:0'>Auf eine Version klicken zum Auf- oder Zuklappen.</p>"]
    for i, (ver, datum, titel, punkte) in enumerate(VERSIONEN):
        is_open = ver in open_versions
        badge = (f" <span style='background:{acc};color:white;border-radius:8px;padding:1px 8px;"
                 f"font-size:11px'>&nbsp;aktuell&nbsp;</span>" if i == 0 else "")
        arrow = "▾" if is_open else "▸"
        n = sum(len(v) for _, v in gruppiert(punkte))
        parts.append(f"<table width='100%' cellspacing='0' cellpadding='6' style='border-bottom:1px solid {line}'>"
                     f"<tr><td><a href='toggle:{ver}' style='text-decoration:none;color:{text}'>"
                     f"<span style='font-size:15px'><b>{arrow}&nbsp; Version {ver}</b> – {html.escape(titel)}</span>"
                     f"</a>{badge}<span style='color:{muted};font-size:12px'>&nbsp;&nbsp;{datum} · {n} Neuerungen"
                     f"</span></td></tr></table>")
        if is_open:
            for grp, items in gruppiert(punkte):
                parts.append(f"<div style='margin:10px 0 2px 22px;color:{acc};font-weight:600'>"
                             f"{html.escape(grp)}</div><div style='margin-left:22px'>"
                             + "".join(f"<div style='margin:3px 0 3px 10px'>– {html.escape(p)}</div>"
                                       for p in items) + "</div>")
            parts.append("<div style='height:8px'></div>")
    parts.append("</div>")
    return "".join(parts)


def release_notes(ver):
    """Markdown für GitHub-Releases (Überbegriffe + Striche)."""
    for v, datum, titel, punkte in VERSIONEN:
        if v == ver:
            md = [f"**{titel}** ({datum})", ""]
            for grp, items in gruppiert(punkte):
                md += [f"**{grp}**"] + [f"- {p}" for p in items] + [""]
            return "\n".join(md)
    return ""
