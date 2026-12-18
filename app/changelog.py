"""Versionsverlauf – wird in den Einstellungen unter „Versionen“ angezeigt.
Neue Version: oben einen Eintrag ergänzen und core.VERSION anpassen."""
import html

VERSIONEN = [
    ("0.15.2", "Dezember 2026", "Automatische Updates", [
        'Automatische Updates: Quittly sucht beim Start (einmal am Tag) nach einer neuen Version und installiert sie auf Wunsch mit einem Klick',
        'Einstellungen → Versionen: „Jetzt nach Updates suchen“, automatische Suche ein/aus, Versionen überspringen (und wieder anbieten)',
        'Neue Versionen werden automatisch auf GitHub gebaut (Windows-Installer, Mac für Apple-Chip und Intel) – kein eigenes Bauen mehr nötig',
    ]),
    ("0.15.1", "Dezember 2026", "Sammelzahlungen, Tastenkürzel und mehr Tempo", [
        'Eine Zahlung für mehrere Rechnungen: Buchungen → Mehr ▾ → „🧾 Rechnungen zuordnen …“ – Betrag verteilen, auch Teilzahlungen; die Buchung bleibt eine Buchung wie am Kontoauszug',
        'Rechnung auf „Bezahlt“: neuer Knopf „Sammelzahlung / Teilzahlung …“; Rechnungsliste zeigt „teilw. – offen …“, Mahnungen ziehen Bezahltes ab',
        'Bankimport/Abgleich erkennt Sammelzahlungen (mehrere Rechnungsnummern im Verwendungszweck oder passende Summe beim selben Kunden)',
        'Kontakt löschen, der noch verwendet wird: auf anderen Kontakt übertragen (Duplikate zusammenführen, fehlende Angaben übernehmen) oder ohne Kontakt lassen (Buchungen werden markiert, Hinweis in der Übersicht)',
        'Neuer Einstellungs-Reiter „Tastenkürzel“: alle Kürzel beschrieben und frei änderbar (Strg+N neu, Strg+F suchen, Strg+K überall suchen, Entf löschen, Strg+1…9 Bereiche, Strg+S speichern …)',
        'Überall suchen (Strg+K): Kunden, Aufträge, Rechnungen und Buchungen in einem Suchfeld – Enter öffnet',
        'Beleg (PDF/Foto) einfach auf eine Buchungszeile ziehen – wird angehängt',
        'Schneller: Buchungsliste baut sich bei vielen Buchungen ein Vielfaches schneller auf (Kategorie-Auswahl erst beim Anklicken), Programmstart 1–2 s schneller (Karte lädt erst bei Bedarf), Zahlungsvorschläge werden zwischengespeichert, Datenbank-Indizes',
    ]),
    ("0.15", "Dezember 2026", "Karten, Location-Fotos und Feinschliff", [
        '🗺 Karte beim Kunden: Knopf neben der Adresse – Pin auf der Karte, Entfernung und Fahrzeit von deiner Startadresse, „+ Fahrt anlegen“ und „In Google Maps öffnen“',
        '🗺 Karte im Auftrag neben „Ort“ (ohne Ort: Kundenadresse); „+ Fahrt anlegen“ verknüpft die Fahrt gleich mit dem Auftrag',
        'Karten laden nur auf Knopfdruck und haben jetzt abgerundete Ecken',
        'Auftrag: Häkchen „= Kundenadresse“ beim Ort – übernimmt die Adresse des Kunden automatisch',
        'Location & Technik: Fotos der Location (hineinziehen, Doppelklick öffnet groß), optional in der Auftragsmappe',
        'Galerie-Link mit Passwort (sichtbar), „Kopieren“ und „✉ An Kunden …“ mit fertigem E-Mail-Text',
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
        '📄 Auftragsmappe: alle Infos zum Auftrag als ein PDF – Bereiche per Häkchen wählbar (wird gemerkt), danach öffnen, per E-Mail senden oder teilen (WhatsApp, Smartphone-Link …)',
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


def changelog_html():
    from . import theme as T
    acc = T.accent()
    muted = T.d("#6b7280")
    text = T.d("#1f2937")
    parts = [f"<div style='color:{text}'><h2 style='margin:0 0 4px 0'>Versionsverlauf</h2>"
             f"<p style='color:{muted};margin-top:0'>Was sich in den einzelnen Versionen geändert und verbessert hat."
             f"</p>"]
    for i, (ver, datum, titel, punkte) in enumerate(VERSIONEN):
        badge = (f" <span style='background:{acc};color:white;border-radius:8px;padding:1px 8px;"
                 f"font-size:11px'>&nbsp;aktuell&nbsp;</span>" if i == 0 else "")
        parts.append(f"<h3 style='margin:18px 0 2px 0'>Version {ver} – {html.escape(titel)}{badge}</h3>"
                     f"<div style='color:{muted};font-size:12px;margin-bottom:4px'>{datum}</div><ul "
                     f"style='margin-top:2px'>"
                     + "".join(f"<li style='margin:2px 0'>{html.escape(p)}</li>" for p in punkte) + "</ul>")
    parts.append("</div>")
    return "".join(parts)
