"""Inhalt des Steuer-Wikis. Eigene Zusammenfassungen, geprüft am 23.12.2026 an USP, WKO, BMF und RIS.

Je Eintrag: id, bereich, titel, suche (weitere Suchwörter), bis (letztes Jahr, für das die Werte geprüft sind; None = zeitlos),
text (HTML), beispiel, quittly („so rechnet Quittly“), gesetz, links [(Name, Adresse)].
"""
GEPRUEFT = "23.12.2026"
BEREICHE = ["Grundlagen", "Umsatzsteuer & Rechnung", "Ausgaben", "Sonderregeln", "Sozialversicherung", "Pflichten",
            "Grenzen von Quittly"]

_USP = "https://www.usp.gv.at/themen/steuern-finanzen/"
_WKO = "https://www.wko.at/steuern/"

EINTRAEGE = [
    # ------------------------------------------------------------ Grundlagen
    dict(id="ear", bereich="Grundlagen", titel="Einnahmen-Ausgaben-Rechnung", bis=2027,
         suche="E/A-Rechnung EAR Gewinn Verlust Gewinnermittlung doppelte Buchhaltung Bilanz Buchführungspflicht",
         text="<p>Die einfache Form der Buchhaltung: <b>Einnahmen minus Ausgaben ergibt den Gewinn.</b> Konten mit Soll und "
              "Haben brauchst du dafür nicht.</p><p>Einzelunternehmen dürfen sie verwenden, solange sie nicht zur doppelten "
              "Buchhaltung verpflichtet sind. Die Umsatzgrenze dafür liegt 2026 bei 700.000 €, ab 2027 bei 1 Mio. €. Eine GmbH "
              "muss immer doppelt buchen.</p>",
         beispiel="Einnahmen 4.000 €, Ausgaben 1.300 € → Gewinn 2.700 €.",
         quittly="Quittly führt genau diese Rechnung. Die Übersicht und der Export zeigen Einnahmen, Ausgaben und Gewinn je Jahr.",
         gesetz="§ 4 Abs. 3 EStG 1988, § 189 UGB",
         links=[("WKO: Einnahmen-Ausgaben-Rechnung", _WKO + "einnahmen-ausgaben-rechnung"),
                ("BMF: Buchführungsgrenzen", "https://www.bmf.gv.at/presse/pressemeldungen/2026/april-2026/buchfuehrungsgrenzen.html")]),
    dict(id="zufluss", bereich="Grundlagen", titel="Wann zählt eine Zahlung? (Zufluss-Abfluss)", bis=None,
         suche="Zuflussprinzip Abflussprinzip Zahlungsdatum Rechnungsdatum Jahreswechsel 15 Tage Steuerjahr Silvester",
         text="<p>Es zählt der Tag, an dem das <b>Geld fließt</b>, nicht das Datum der Rechnung.</p><p><b>Ausnahme am "
              "Jahreswechsel:</b> Zahlungen, die regelmäßig wiederkehren (Miete, Versicherung, Löhne), gehören zu dem Jahr, für "
              "das sie gedacht sind, wenn sie höchstens 15 Tage davor oder danach fließen. Für eine einzelne Kundenrechnung gilt "
              "das nicht.</p>",
         beispiel="Rechnung vom 20. Dezember, der Kunde zahlt am 8. Jänner → Einnahme im neuen Jahr.",
         quittly="Gerechnet wird mit dem Zahlungsdatum der Buchung. Eine offene Rechnung zählt erst, wenn sie bezahlt ist. Für die "
                 "15-Tage-Ausnahme gibt es in der Buchung unter „Mehr“ das Feld <b>Steuerjahr</b>.",
         gesetz="§ 19 EStG 1988",
         links=[("WKO: Geldflussprinzip", _WKO + "geldflussprinzip-einnahmen-ausgaben-rechnung")]),
    dict(id="e1a", bereich="Grundlagen", titel="Steuererklärung: E1 und Beilage E1a", bis=None,
         suche="FinanzOnline Kennzahl KZ Formular Einkommensteuererklärung Beilage E1a-K Anlageverzeichnis",
         text="<p>Das Formular <b>E1</b> ist die Einkommensteuererklärung, die Beilage <b>E1a</b> enthält die Zahlen deines "
              "Betriebs. Jede Ausgabenart hat dort eine Kennzahl. Wer die Kleinunternehmerpauschalierung nimmt, verwendet die "
              "kürzere Beilage <b>E1a-K</b>.</p><p>Eine eigene Aufstellung musst du nicht mitschicken, aber aufheben. Für Geräte "
              "über der GWG-Grenze brauchst du ein Anlageverzeichnis.</p>",
         beispiel="Werbung kommt in Kennzahl 9200, Reisekosten in 9160.",
         quittly="Jede Kategorie hat eine Kennzahl (Einstellungen → Buchhaltung & Texte). „Exportieren & Abschluss → Steuererklärung (E1a)“ "
                 "zeigt die Summen zum Abtippen. Vergleiche die Kennzahlen mit dem aktuellen Formular. Das Anlageverzeichnis steckt "
                 "im Excel-Export (Blatt „Equipment“).",
         gesetz="§§ 42, 44 EStG 1988",
         links=[("USP: Einnahmen-Ausgaben-Rechnung", _USP + "steuerliche-gewinnermittlung/einnahmen-ausgaben-rechnung.html"),
                ("BMF: Formulare", "https://formulare.bmf.gv.at/")]),
    dict(id="fristen", bereich="Grundlagen", titel="Fristen für die Steuererklärung", bis=None,
         suche="Abgabefrist 30. April 30. Juni wann abgeben Termin",
         text="<p>Bist du zur Einkommensteuererklärung verpflichtet, gilt für das vergangene Jahr:</p><ul><li>auf Papier bis "
              "<b>30. April</b></li><li>über FinanzOnline bis <b>30. Juni</b></li></ul><p>Mit einer Steuerberatung gelten oft "
              "längere Fristen. Fordert dich das Finanzamt auf, zählt das Datum im Schreiben.</p>",
         beispiel="Steuererklärung für 2026 über FinanzOnline: bis 30. Juni 2027.",
         quittly="Quittly erinnert nicht an diese Fristen. Der Jahresabschluss prüft, ob für das Jahr noch etwas fehlt.",
         gesetz="§ 134 BAO",
         links=[("AK: Fristen", "https://wien.arbeiterkammer.at/beratung/steuerundeinkommen/freiedienstnehmer/steuerrecht/"
                                 "Fristen_fuer_Meldung_und_Steuererklaerung.html")]),
    # ------------------------------------------------------------ Umsatzsteuer & Rechnung
    dict(id="kleinunternehmer", bereich="Umsatzsteuer & Rechnung", titel="Kleinunternehmer-Grenze", bis=2027,
         suche="55.000 60.500 Umsatzsteuer USt Toleranz 10 Prozent Vorsteuer Mehrwertsteuer befreit Umsatzgrenze KU",
         text="<p>Bis <b>55.000 € Umsatz im Jahr</b> (brutto) verrechnest du keine Umsatzsteuer. Die Grenze darf auch im Vorjahr "
              "nicht überschritten sein. Dafür bekommst du die Umsatzsteuer aus deinen Einkäufen nicht zurück.</p><p><b>Toleranz:</b> "
              "Bis 60.500 € (10 % darüber) bleibst du im laufenden Jahr noch befreit, ab dem nächsten Jahr fällt Umsatzsteuer an. "
              "Darüber ist schon der Umsatz steuerpflichtig, mit dem du die 60.500 € überschreitest.</p><p>Nicht mitgezählt wird "
              "unter anderem der <b>Verkauf von eigenem Equipment</b>.</p>",
         beispiel="58.000 € Umsatz in 2027 → 2027 noch ohne Umsatzsteuer, 2028 mit.",
         quittly="Die Karte „Kleinunternehmer-Grenze“ in der Übersicht zählt bezahlte Einnahmen des Jahres ohne Equipment-Verkäufe "
                 "(Kategorie „Anlagenverkauf“). Rechnungen mit Umsatzsteuer kann Quittly nicht schreiben.",
         gesetz="§ 6 Abs. 1 Z 27 UStG 1994",
         links=[("WKO: Kleinunternehmerregelung", _WKO + "kleinunternehmerregelung-umsatzsteuer"),
                ("WKO: Neuerungen 2027", "https://www.wko.at/epu/neuerungen")]),
    dict(id="rechnung", bereich="Umsatzsteuer & Rechnung", titel="Was muss auf die Rechnung?", bis=2027,
         suche="Rechnungsmerkmale Pflichtangaben Kleinbetragsrechnung 400 Adresse Leistungsdatum Lieferdatum UID Rechnungsnummer",
         text="<p>Kleinunternehmer dürfen seit 2025 <b>vereinfachte Rechnungen</b> schreiben, egal wie hoch der Betrag ist. Drauf "
              "müssen dann:</p><ul><li>dein Name und deine Anschrift</li><li>was du geleistet hast (Art und Menge)</li><li>Tag oder "
              "Zeitraum der Leistung</li><li>Betrag</li><li>Ausstellungsdatum</li><li>Hinweis auf die Befreiung von der "
              "Umsatzsteuer</li></ul><p>Name und Adresse des Kunden, eine fortlaufende Nummer und die UID sind dabei nicht "
              "vorgeschrieben. <b>Empfehlenswert sind sie trotzdem</b>, weil Firmenkunden sie meist verlangen und du selbst den "
              "Überblick behältst.</p><p>Umsatzsteuer darf nie draufstehen. Tut sie es doch, schuldest du sie dem Finanzamt.</p>",
         beispiel="Hinweis z. B.: „Umsatzsteuerfrei aufgrund der Kleinunternehmerregelung“.",
         quittly="Der Hinweis kommt aus der Vorlage (Angebote & Rechnungen → Vorlagen → Steuerhinweis). Lieferdatum, Kunde und Nummer "
                 "druckt Quittly immer mit. Achte darauf, dass beim Kunden die Adresse eingetragen ist.",
         gesetz="§ 11 UStG 1994",
         links=[("WKO: FAQ Kleinunternehmer", _WKO + "kleinunternehmerregelung-oesterreich-faq"),
                ("USP: Rechnung", _USP + "umsatzsteuer-ueberblick/rechnung.html")]),
    dict(id="nummern", bereich="Umsatzsteuer & Rechnung", titel="Rechnungsnummern", bis=None,
         suche="fortlaufend Nummernkreis Lücke Rechnungsnummer Storno Nummernformat",
         text="<p>Jede Nummer kommt nur einmal vor und läuft fort. Mehrere Reihen nebeneinander sind erlaubt, zum Beispiel jedes "
              "Jahr eine neue. Mit welcher Zahl du beginnst, ist frei. Bei vereinfachten Rechnungen (siehe <a href='wiki:rechnung'>"
              "Was muss auf die Rechnung?</a>) ist die Nummer nicht Pflicht, eine saubere Reihe erspart dir aber Fragen.</p>"
              "<p>Eine falsche Rechnung wird storniert und neu geschrieben, nicht gelöscht.</p>",
         beispiel="RE-2027-001, RE-2027-002, RE-2027-003 …",
         quittly="Die Nummer wird erst beim Fertigstellen fix vergeben, davor siehst du die voraussichtliche. Fertige Rechnungen sind "
                 "gesperrt. „Korrigieren“ storniert die alte und legt eine neue an. Das Format stellst du unter Einstellungen → "
                 "Buchhaltung & Texte ein.",
         gesetz="§ 11 Abs. 1 Z 3 lit. h UStG 1994",
         links=[("WKO: Rechnungen richtig ausstellen", _WKO + "rechnung-richtig-ausstellen")]),
    dict(id="erechnung", bereich="Umsatzsteuer & Rechnung", titel="E-Rechnung", bis=2027,
         suche="ebInterface elektronische Rechnung PDF XML Bund Behörde 2030",
         text="<p>Eine normale PDF-Rechnung per E-Mail ist in Österreich zwischen Firmen in Ordnung, wenn der Kunde einverstanden "
              "ist. Nur Rechnungen an den <b>Bund</b> müssen als strukturierte E-Rechnung geschickt werden.</p><p>Ab 1. Juli 2030 "
              "kommt eine Pflicht für bestimmte Rechnungen zwischen Firmen in verschiedenen EU-Ländern.</p>",
         beispiel="", quittly="Quittly erstellt PDF-Rechnungen, keine strukturierten E-Rechnungen.",
         gesetz="§ 11 Abs. 2 UStG 1994",
         links=[("WKO: Neuerungen 2027", "https://www.wko.at/epu/neuerungen")]),
    dict(id="reversecharge", bereich="Umsatzsteuer & Rechnung", titel="Reverse Charge: Abos und Dienste aus dem Ausland", bis=2026,
         suche="Adobe Google Canva Meta Werbung Software Irland Umkehr der Steuerschuld Steuerschuldnerschaft Leistungsempfänger UVA ausländische Rechnung",
         text="<p>Kaufst du als Unternehmer eine Dienstleistung bei einer Firma im EU-Ausland (Software-Abo, Online-Werbung), steht auf der "
              "Rechnung oft <b>keine Umsatzsteuer</b>, dafür ein Hinweis wie „Reverse Charge“. Dann schuldest <b>du</b> die österreichische "
              "Umsatzsteuer, <b>auch als Kleinunternehmer</b>. Du rechnest sie selbst dazu (meist 20 %), meldest sie mit einer "
              "Umsatzsteuervoranmeldung und zahlst sie ans Finanzamt. Als Vorsteuer zurückholen kannst du sie nicht.</p><p>Steht auf der Rechnung "
              "normale Umsatzsteuer, hat dich der Anbieter wie eine Privatperson behandelt. Trägst du bei ihm deine UID ein, wechselt er auf "
              "Reverse Charge.</p>",
         beispiel="Werbung um 100 € netto aus Irland mit Hinweis „Reverse Charge“ → 20 € Umsatzsteuer meldest und zahlst du selbst. Kosten: 120 €.",
         quittly="Quittly berechnet und meldet diese Steuer nicht. Beim Import weist es dich auf solche Belege hin. Was du ans Finanzamt zahlst, trägst "
                 "du als eigene Ausgabe ein. Frag bei der ersten solchen Rechnung kurz beim Finanzamt oder einer Steuerberatung nach.",
         gesetz="§ 3a Abs. 6, § 19 Abs. 1 UStG 1994",
         links=[("WKO: Kleinunternehmer und UID", _WKO + "gruenderinnen-uid-nummern")]),
    dict(id="kundeeu", bereich="Umsatzsteuer & Rechnung", titel="Firmenkunde in Deutschland oder der EU", bis=2026,
         suche="Rechnung Ausland deutsche Firma UID Zusammenfassende Meldung ZM netto Reverse Charge Hochzeit Deutschland Kunde",
         text="<p>Arbeitest du für eine <b>Firma</b> in einem anderen EU-Land, gilt die Leistung meist dort als erbracht. Dann gilt auch deine "
              "Kleinunternehmer-Befreiung dafür nicht, sondern:</p><ul><li>du brauchst eine <b>UID-Nummer</b> (Antrag beim Finanzamt)</li><li>die "
              "Rechnung ist netto und enthält <b>beide UID-Nummern</b> und den Hinweis „Steuerschuldnerschaft des Leistungsempfängers (Reverse "
              "Charge)“</li><li>du meldest den Umsatz in der <b>Zusammenfassenden Meldung</b>, spätestens am letzten Tag des Folgemonats nach dem "
              "Meldezeitraum</li></ul><p>Prüfe die UID des Kunden vorher (FinanzOnline oder EU-Abfrage VIES). Für <b>Privatkunden</b> und einige "
              "Leistungen, etwa rund um Grundstücke oder Eintritte zu Veranstaltungen, gelten andere Regeln.</p>",
         beispiel="Produktfotos für eine GmbH in Passau, 800 € → Rechnung über 800 € ohne Umsatzsteuer, mit beiden UID-Nummern.",
         quittly="Leg dafür unter Rechnungen → Vorlagen eine Kopie deiner Vorlage an und ändere den Steuerhinweis. Die UID des Kunden schreibst du unter "
                 "seine Adresse. Die Zusammenfassende Meldung erstellt Quittly nicht.",
         gesetz="§ 3a Abs. 6, § 11 Abs. 1a, Art. 21 Abs. 3 UStG 1994",
         links=[("WKO: Kleinunternehmer und UID", _WKO + "gruenderinnen-uid-nummern"),
                ("EU: UID prüfen (VIES)", "https://ec.europa.eu/taxation_customs/vies/")]),
    # ------------------------------------------------------------ Ausgaben
    dict(id="gwg", bereich="Ausgaben", titel="GWG – geringwertige Wirtschaftsgüter", bis=2026,
         suche="1.000 Euro sofort absetzen Sofortabschreibung Equipment Kamera Objektiv kleines Gerät",
         text="<p>Geräte bis <b>1.000 €</b> pro Stück kannst du im Jahr der Zahlung zur Gänze absetzen. Für Kleinunternehmer zählt "
              "der <b>Bruttopreis</b>.</p><p>Teile, die nur zusammen einen Sinn ergeben, gelten als ein Gerät.</p>",
         beispiel="Objektiv um 600 € → 600 € Ausgabe im Kaufjahr.",
         quittly="Buchungen der Kategorie „Arbeitsmittel“ oder „Equipment“ bis 1.000 € werden sofort abgesetzt, darüber als AfA. "
                 "Es zählt der volle Preis, auch wenn du wegen Privatnutzung nur einen Teil "
                 "absetzt.",
         gesetz="§ 13 EStG 1988",
         links=[("USP: Geringwertige Wirtschaftsgüter", _USP + "steuerliche-gewinnermittlung/weitere-informationen-zur-steuerlichen-"
                 "gewinnermittlung/betriebseinnahmen-und-ausgaben/geringwertige-wirtschaftsgueter.html")]),
    dict(id="afa", bereich="Ausgaben", titel="AfA – Abschreibung", bis=None,
         suche="Absetzung für Abnutzung Nutzungsdauer Restwert Buchwert linear degressiv Halbjahresregel Halbjahres-AfA Anlagegut",
         text="<p>Kostet ein Gerät mehr als 1.000 €, verteilst du die Kosten <b>gleichmäßig auf die Jahre</b>, in denen du es "
              "voraussichtlich nutzt.</p><p><b>Halbjahresregel:</b> Nutzt du es im ersten Jahr höchstens sechs Monate, zählt nur die "
              "halbe Jahresrate. Der Rest kommt am Ende dazu.</p>",
         beispiel="Kamera um 2.000 €, 5 Jahre, gekauft im Oktober → 200 € im ersten Jahr, vier Jahre je 400 €, dann noch 200 €.",
         quittly="Die Nutzungsdauer stellst du beim Gerät ein (Standard 5 Jahre). Quittly rechnet linear. Ab Kaufdatum 1. Juli gilt "
                 "automatisch die halbe Rate. Hast du das Gerät erst später in Betrieb genommen, passt das eventuell nicht. Die "
                 "degressive AfA rechnet Quittly nicht.",
         gesetz="§§ 7, 8 EStG 1988",
         links=[("WKO: Broschüre E/A-Rechnung", "https://www.wko.at/ooe/steuern/einnahmen-ausgabenrechnung-broschuere.pdf")]),
    dict(id="einlage", bereich="Ausgaben", titel="Private Kamera ins Unternehmen nehmen", bis=None,
         suche="Einlage Privatvermögen Betriebsvermögen Teilwert schon gehabt vor Gründung gebrauchte Ausrüstung einbringen",
         text="<p>Nutzt du ein Gerät, das du schon privat hattest, für dein Unternehmen, kannst du es <b>einlegen</b>. Es zählt der <b>Wert an diesem "
              "Tag</b> (Teilwert), nicht der damalige Kaufpreis. Von diesem Wert rechnest du die Abschreibung über die restliche Nutzungsdauer.</p>"
              "<p>Heb die alte Rechnung auf und notier, wie du auf den Wert kommst, zum Beispiel mit Preisen vergleichbarer Gebrauchtgeräte. Wie du "
              "mit Geräten unter 1.000 € umgehst, klärst du am besten mit dem Finanzamt oder einer Steuerberatung.</p>",
         beispiel="Kamera 2023 privat um 2.400 € gekauft, bei der Einlage noch 1.500 € wert → du schreibst 1.500 € ab, nicht 2.400 €.",
         quittly="Unter Equipment ein neues Gerät anlegen: Preis = Wert am Tag der Einlage, Kaufdatum = Tag der Einlage. Eine Buchung brauchst du "
                 "dafür nicht, es ist ja kein Geld geflossen.",
         gesetz="§ 6 Z 5 EStG 1988", links=[]),
    dict(id="verkauf", bereich="Ausgaben", titel="Equipment verkaufen oder ausscheiden", bis=None,
         suche="Anlagenverkauf Restbuchwert kaputt verloren Verkaufspreis 9060 gebraucht",
         text="<p>Verkaufst du ein abgesetztes Gerät, ist der <b>Verkaufspreis eine Einnahme</b>. Was steuerlich noch nicht "
              "abgeschrieben war (Restwert), wird im selben Jahr zur Ausgabe. Geht ein Gerät kaputt, zählt ebenfalls der "
              "Restwert.</p><p>Für die <a href='wiki:kleinunternehmer'>Kleinunternehmer-Grenze</a> zählt der Verkauf nicht.</p>",
         beispiel="Restwert 800 €, verkauft um 1.000 € → 200 € Gewinn.",
         quittly="Beim Gerät „Verkauft / ausgeschieden“ anhaken und „Einnahme anlegen …“ drücken. Der Restwert wird automatisch "
                 "abgesetzt.",
         gesetz="§ 4 Abs. 3, § 8 Abs. 4 EStG 1988", links=[]),
    dict(id="privatanteil", bereich="Ausgaben", titel="Privatanteil", bis=None,
         suche="gemischt genutzt Handy Laptop Internet privat betrieblich Prozent",
         text="<p>Nutzt du etwas auch privat, darfst du nur den <b>betrieblichen Anteil</b> absetzen. Den Anteil schätzt du "
              "nachvollziehbar, am besten mit einer kurzen Notiz, wie du darauf kommst.</p>",
         beispiel="Handytarif 240 € im Jahr, 40 % privat → 144 € Ausgabe.",
         quittly="In der Buchung gibt es das Feld „Privatanteil“ in Prozent. Abgesetzt und abgeschrieben wird nur der Rest.",
         gesetz="§ 4 Abs. 4, § 20 EStG 1988", links=[]),
    dict(id="kmgeld", bereich="Ausgaben", titel="Kilometergeld", bis=2026,
         suche="Fahrtkosten Auto PKW 0,50 Fahrtenbuch Motorrad Fahrrad Mitfahrer Reise Diäten",
         text="<p>Für betriebliche Fahrten mit dem Privatauto setzt du <b>0,50 € pro Kilometer</b> ab, höchstens für 30.000 km im "
              "Jahr. Treibstoff, Versicherung, Reparaturen und Wertverlust sind darin enthalten und dürfen nicht zusätzlich "
              "abgesetzt werden.</p><ul><li>Motorrad und Fahrrad: 0,25 €</li><li>je Mitfahrer: 0,15 €</li></ul><p>Fährst du mehr als "
              "die Hälfte der Kilometer betrieblich, gelten statt des Kilometergelds die tatsächlichen Kosten.</p><p>Du brauchst "
              "ein <b>Fahrtenbuch</b> oder andere Unterlagen: Datum, Strecke, Kilometer und Zweck jeder Fahrt.</p>",
         beispiel="Hochzeit in 42 km Entfernung, hin und zurück 84 km → 42 € Ausgabe.",
         quittly="Das Fahrtenbuch rechnet jede Fahrt mit dem Satz aus Einstellungen → Buchhaltung & Texte. Ab dem "
                 "30.001. Kilometer im Jahr zählt nichts mehr dazu. Kilometerstände erfasst Quittly nicht.",
         gesetz="§ 4 Abs. 4, § 26 Z 4 EStG 1988, Kilometergeldverordnung",
         links=[("BMF: Kilometergeld", "https://www.bmf.gv.at/steuern/fahrzeuge/kilometergeld.html"),
                ("WKO: FAQ Kfz-Aufwand", _WKO + "abschreibung-von-kfz-aufwand-faq")]),
    dict(id="homeoffice", bereich="Ausgaben", titel="Arbeitsplatzpauschale (Homeoffice)", bis=2027,
         suche="Arbeitszimmer Home Office 1.200 300 Büro zu Hause Schreibtisch ergonomisch",
         text="<p><b>2026 zum letzten Mal:</b> 1.200 € im Jahr, wenn du kein anderes Büro hast, sonst 300 €. Ab 2027 ist die "
              "Pauschale abgeschafft.</p><p>Weiterhin absetzbar sind Arbeitsmittel wie Computer und ergonomische Möbel bis 300 € im "
              "Jahr. Ein eigenes Arbeitszimmer in der Wohnung geht nur unter strengen Voraussetzungen.</p>",
         beispiel="", quittly="Quittly setzt die Pauschale nicht automatisch an. Für 2026 trägst du sie direkt in FinanzOnline ein.",
         gesetz="§ 4 Abs. 4 Z 8 EStG 1988",
         links=[("WKO: Abschaffung ab 2027", _WKO + "abschaffung-arbeitsplatzpauschale-ab-2027")]),
    # ------------------------------------------------------------ Sonderregeln
    dict(id="gewinnfreibetrag", bereich="Sonderregeln", titel="Gewinnfreibetrag", bis=2027,
         suche="Grundfreibetrag 15 Prozent 33.000 4.950 steuerfrei GFB",
         text="<p>Von den ersten 33.000 € Gewinn sind <b>15 % steuerfrei</b>, höchstens also 4.950 €. Dafür musst du nichts "
              "investieren, und das Finanzamt zieht ihn von selbst ab. Er steht dir auch bei einer Pauschalierung zu.</p><p>Für "
              "Gewinne darüber gibt es mehr, wenn du in bestimmte Anlagen investierst.</p>",
         beispiel="Gewinn 3.000 € → 450 € frei → 2.550 € werden versteuert.",
         quittly="Der Gewinn in Quittly ist immer <b>vor</b> dem Gewinnfreibetrag.",
         gesetz="§ 10 EStG 1988", links=[("WKO: Gewinnfreibetrag", _WKO + "der-gewinnfreibetrag")]),
    dict(id="ifb", bereich="Sonderregeln", titel="Investitionsfreibetrag (IFB)", bis=2027,
         suche="20 Prozent zusätzlich absetzen neue Kamera kaufen 2026 Öko-IFB Investition Freibetrag",
         text="<p>Für neue Geräte, die du über mehrere Jahre abschreibst, darfst du im Kaufjahr <b>zusätzlich</b> zur AfA einen Teil des Preises abziehen: "
              "<b>20 %</b> für Käufe von November 2025 bis Ende 2026, ab 2027 wieder 10 %. Die Abschreibung wird dadurch nicht kleiner.</p>"
              "<p><b>Nicht möglich</b> bei:</p><ul><li>gebrauchten Geräten</li><li>Geräten, die du als <a href='wiki:gwg'>GWG</a> sofort absetzt</li><li>"
              "weniger als vier Jahren Nutzungsdauer</li><li>Pkw und Kombi (außer Elektroautos)</li><li>der <a href='wiki:pauschal'>Pauschalierung</a></li></ul>"
              "<p>Du beantragst ihn in der Steuererklärung für das Kaufjahr und vermerkst ihn im Anlageverzeichnis. Verkaufst du das Gerät innerhalb "
              "von vier Jahren, zählt der Freibetrag wieder als Gewinn.</p>",
         beispiel="Neue Kamera um 3.000 € im Juni 2026 → 600 € Freibetrag zusätzlich zur Abschreibung.",
         quittly="Quittly rechnet den Freibetrag nicht ein. Du trägst ihn selbst in die Steuererklärung ein.",
         gesetz="§ 11, § 124b Z 480 EStG 1988",
         links=[("USP: Investitionsfreibetrag", _USP + "steuerliche-gewinnermittlung/weitere-informationen-zur-steuerlichen-gewinnermittlung/"
                 "betriebseinnahmen-und-ausgaben/investitionsfreibetrag.html"), ("WKO: Sätze ab 2027", _WKO + "investitionsfreibetrag-ab-2027")]),
    dict(id="pauschal", bereich="Sonderregeln", titel="Kleinunternehmerpauschalierung", bis=2027,
         suche="Pauschale 20 Prozent 45 Prozent Dienstleistung E1a-K Betriebsausgabenpauschale Basispauschalierung",
         text="<p>Statt der echten Ausgaben kannst du pauschal einen Teil der Einnahmen absetzen:</p><ul><li><b>20 %</b> bei "
              "Dienstleistungsbetrieben, höchstens 11.000 €</li><li><b>45 %</b> bei den übrigen, höchstens 24.750 €</li></ul>"
              "<p>Dazu kommen die Beiträge zur Sozialversicherung. Möglich ist das bis zur "
              "<a href='wiki:kleinunternehmer'>Kleinunternehmer-Grenze</a>. Welcher Satz gilt, hängt von deiner Branche ab. "
              "Wechselst du später zurück zu den echten Ausgaben, gibt es Sperrfristen.</p>",
         beispiel="Einnahmen 10.000 €, Dienstleistung → 2.000 € pauschal. Sind deine echten Ausgaben höher, lohnt es sich nicht.",
         quittly="Der E1a-Export vergleicht deinen echten Gewinn mit beiden Pauschalen. Entscheiden musst du selbst.",
         gesetz="§ 17 Abs. 3a EStG 1988",
         links=[("USP: Kleinunternehmerpauschalierung", _USP + "steuerliche-gewinnermittlung/weitere-informationen-zur-steuerlichen-"
                 "gewinnermittlung/pauschalierung-weitere-infos/kleinunternehmerpauschalierung.html"),
                ("WKO: Pauschalierung", _WKO + "pauschalierung-kleinunternehmer")]),
    dict(id="nebenjob", bereich="Sonderregeln", titel="Selbständig neben dem Job", bis=2026,
         suche="730 Euro Veranlagungsfreibetrag nebenberuflich Angestellter Lohnsteuer Arbeitnehmerveranlagung Zuverdienst "
               "Steuerausgleich",
         text="<p>Gehalt und Gewinn werden <b>zusammengezählt</b>. Der Gewinn wird also mit dem Steuersatz belastet, der für dein "
              "gesamtes Einkommen gilt.</p><p>Eine Einkommensteuererklärung ist 2026 Pflicht, wenn dein Gewinn neben dem Gehalt "
              "<b>730 €</b> übersteigt und dein gesamtes Einkommen über 14.769 € liegt. Bis 730 € bleibt der Gewinn steuerfrei.</p>"
              "<p>Schau auch in deinen Dienstvertrag, ob du eine Nebentätigkeit melden musst.</p>",
         beispiel="Gewinn 600 € neben dem Gehalt → keine Steuer darauf. Gewinn 3.000 € → Erklärung mit E1 und E1a.",
         quittly="Die Übersicht zeigt den Hinweis zur 730-€-Grenze. Dein Gehalt kennt Quittly nicht, die Steuer rechnet es deshalb "
                 "nicht aus.",
         gesetz="§§ 41, 42 EStG 1988",
         links=[("BMF: Erklärungspflicht", "https://www.bmf.gv.at/themen/steuern/fuer-unternehmen/einkommensteuer/"
                 "einkommensteuererklaerungspflicht.html"),
                ("WKO: Im Nebenberuf Unternehmer", _WKO + "im-nebenberuf-unternehmer")]),
    dict(id="tarif", bereich="Sonderregeln", titel="Einkommensteuer-Stufen", bis=2027,
         suche="Steuertarif Grenzsteuersatz Prozent 13.539 13.846 Steuersatz",
         text="<table cellpadding='5'><tr><td><b>Satz</b></td><td><b>2026 bis</b></td><td><b>2027 bis</b></td></tr>"
              "<tr><td>0 %</td><td>13.539 €</td><td>13.846 €</td></tr><tr><td>20 %</td><td>21.992 €</td><td>22.491 €</td></tr>"
              "<tr><td>30 %</td><td>36.458 €</td><td>37.285 €</td></tr><tr><td>40 %</td><td>70.365 €</td><td>71.960 €</td></tr>"
              "<tr><td>48 %</td><td>104.859 €</td><td>107.236 €</td></tr><tr><td>50 %</td><td>1 Mio. €</td><td>1 Mio. €</td></tr>"
              "<tr><td>55 %</td><td>darüber</td><td>darüber</td></tr></table>"
              "<p>Der höhere Satz gilt immer nur für den Teil über der jeweiligen Stufe.</p>",
         beispiel="Einkommen 40.000 €, dazu 1.000 € Gewinn → darauf fallen 2026 rund 40 % Steuer an (vor Gewinnfreibetrag).",
         quittly="Quittly rechnet keine Steuer aus.", gesetz="§ 33 EStG 1988",
         links=[("WKO: Neuerungen 2027", "https://www.wko.at/epu/neuerungen")]),
    # ------------------------------------------------------------ Sozialversicherung
    dict(id="svs", bereich="Sozialversicherung", titel="SVS ohne Gewerbeschein (Neue Selbständige)", bis=2027,
         suche="SVS 6.613,20 Versicherungsgrenze Sozialversicherung Neue Selbständige Meldung Zuschlag",
         text="<p>Arbeitest du selbständig ohne Gewerbeschein, bist du ab <b>6.613,20 € Gewinn im Jahr</b> bei der SVS "
              "pflichtversichert (Wert für 2026 und 2027). Es zählt der Gewinn laut Einkommensteuerbescheid, nicht der Umsatz.</p>"
              "<p>Rechnest du damit, über die Grenze zu kommen, melde dich innerhalb eines Monats nach Beginn. Merkst du es erst "
              "später, melde es spätestens acht Wochen nach dem Steuerbescheid, sonst kommt ein Zuschlag dazu.</p><p>Welche Tätigkeit "
              "einen Gewerbeschein braucht, sagt dir die WKO oder die Bezirkshauptmannschaft.</p>",
         beispiel="", quittly="Die Karte „SVS-Grenze“ vergleicht deinen Gewinn mit der Grenze aus Einstellungen → Buchhaltung & Texte. Hast du "
                              "einen Gewerbeschein, blende sie in der Übersicht unter „Anpassen“ aus.",
         gesetz="§ 2 Abs. 1 Z 4, § 4 Abs. 1 GSVG",
         links=[("USP: Neue Selbständige", "https://www.usp.gv.at/themen/mitarbeiter-und-gesundheit/einstellung-mitarbeiter-und-arten-"
                 "der-beschaeftigung/weitere-informationen-einstellen-von-personal/neue-selbststaendige.html"),
                ("SVS", "https://www.svs.at/")]),
    dict(id="svsgewerbe", bereich="Sozialversicherung", titel="SVS mit Gewerbeschein", bis=2027,
         suche="Kleinunternehmerregelung Ausnahme Antrag Gewerbe Pflichtversicherung Unfallversicherung",
         text="<p>Mit Gewerbeschein bist du grundsätzlich <b>von Beginn an</b> bei der SVS versichert. Auf Antrag gibt es eine Ausnahme "
              "von Kranken- und Pensionsversicherung, wenn dein Gewinn höchstens 6.613,20 € und dein Umsatz höchstens 55.000 € im "
              "Jahr beträgt. Meist darfst du dafür in den letzten fünf Jahren nicht länger als zwölf Monate versichert gewesen sein. "
              "Die Unfallversicherung bleibt.</p>",
         beispiel="", quittly="Beiträge buchst du mit der Kategorie „Sozialversicherung (SVS)“, sie sind eine Betriebsausgabe.",
         gesetz="§ 4 Abs. 1 Z 7 GSVG",
         links=[("WKO: Sozialversicherung Kleinunternehmer", "https://www.wko.at/sozialversicherung/sozialversicherung-kleinunternehmer")]),
    # ------------------------------------------------------------ Pflichten
    dict(id="anmeldung", bereich="Pflichten", titel="Beginn beim Finanzamt melden", bis=None,
         suche="Verf24 Fragebogen Betriebseröffnung Steuernummer Start Gründung anmelden",
         text="<p>Jede selbständige Tätigkeit meldest du dem Finanzamt <b>innerhalb eines Monats</b>, auch wenn noch keine Steuer "
              "anfällt. Einzelunternehmen nehmen dafür das Formular <b>Verf 24</b>. In FinanzOnline geht es auch über „Weitere "
              "Services → Erklärungswechsel“, wenn du schon eine Steuernummer hast.</p>",
         beispiel="", quittly="Die Steuernummer trägst du unter Einstellungen → Firma ein.", gesetz="§§ 120, 121 BAO",
         links=[("WKO: Fragebogen des Finanzamts", _WKO + "fragebogen-finanzamt-betriebseroeffnung")]),
    dict(id="aufbewahren", bereich="Pflichten", titel="Belege aufbewahren", bis=None,
         suche="7 Jahre sieben Jahre Aufbewahrungsfrist Belege wegwerfen scannen digital Original Kassabon",
         text="<p>Rechnungen, Belege und Aufzeichnungen hebst du <b>sieben Jahre</b> auf, gezählt ab dem Ende des Jahres. Läuft ein "
              "Verfahren, auch länger. Digital ist erlaubt, wenn alles vollständig, geordnet und bis zum Schluss lesbar bleibt.</p>"
              "<p>Kassabons verblassen, fotografiere sie also bald.</p>",
         beispiel="Beleg aus 2026 → aufheben bis Ende 2033.",
         quittly="Belege liegen als Datei im Datenordner und in jeder Sicherung. Der Jahresabschluss legt alles gesammelt ab. Für das "
                 "Aufheben der Sicherungen bist du selbst verantwortlich.",
         gesetz="§ 132 BAO", links=[("RIS: Bundesabgabenordnung", "https://www.ris.bka.gv.at/GeltendeFassung.wxe?"
                                     "Abfrage=Bundesnormen&Gesetzesnummer=10003940")]),
    dict(id="bao131", bereich="Pflichten", titel="Ordentliche Aufzeichnungen (§ 131 BAO)", bis=None,
         suche="Prüfung Betriebsprüfung Änderungen Protokoll Manipulation GoBD Schätzung nachvollziehbar",
         text="<p>Deine Aufzeichnungen sollen vollständig, richtig, zeitnah und für Fachleute verständlich sein. Zu jeder Buchung "
              "gehört ein Beleg.</p><p>Bei Programmen soll der <b>ursprüngliche Inhalt erkennbar bleiben</b>, wenn etwas geändert "
              "wird, und es soll überprüfbar sein, ob alles erfasst wurde, zum Beispiel durch ein Protokoll. Hat das Finanzamt "
              "begründete Zweifel an den Aufzeichnungen, darf es schätzen.</p>",
         beispiel="",
         quittly="Fertige Rechnungen sind gesperrt. <b>Änderungen an Buchungen protokolliert Quittly nicht.</b> Heb deshalb "
                 "Kontoauszüge, Originalbelege und Sicherungen auf. Wer ein Protokoll braucht, sollte ein anderes Programm verwenden.",
         gesetz="§§ 131, 163, 184 BAO",
         links=[("RIS: § 131 BAO", "https://ris.bka.gv.at/Dokumente/Bundesnormen/NOR40274681/NOR40274681.pdf")]),
    dict(id="registrierkasse", bereich="Pflichten", titel="Bargeld, Kassa und Registrierkasse", bis=2026,
         suche="Kassa bar Bankomat Kartenzahlung 15.000 7.500 Belegpflicht Kassenpflicht RKSV Barumsatz",
         text="<p>Eine Registrierkasse brauchst du, wenn <b>beide</b> Grenzen im Jahr überschritten sind: mehr als 15.000 € "
              "Umsatz und davon mehr als 7.500 € bar. Zahlung mit Karte vor Ort zählt als bar, Überweisung und PayPal nicht.</p>"
              "<p>Einen <b>Beleg</b> musst du bei jeder Barzahlung geben, auch ohne Kassenpflicht. Bareinnahmen zeichnest du einzeln "
              "auf.</p>",
         beispiel="20.000 € Umsatz, davon 3.000 € bar → keine Registrierkasse, aber Beleg für jede Barzahlung.",
         quittly="Quittly ist <b>keine Registrierkasse</b>. Barzahlungen trägst du als Buchung mit Zahlungsart „Bar“ ein. Die beiden "
                 "Grenzen überwacht es nicht.",
         gesetz="§§ 131b, 132a BAO",
         links=[("WKO: Registrierkassenpflicht", _WKO + "registrierkassenpflicht-unternehmen"),
                ("BMF: Registrierkassen", "https://www.bmf.gv.at/themen/steuern/fuer-unternehmen/registrierkassen.html")]),
    # ------------------------------------------------------------ Grenzen von Quittly
    dict(id="grenzen", bereich="Grenzen von Quittly", titel="Was Quittly nicht kann", bis=None,
         suche="Einschränkungen fehlt Haftung Gewähr zertifiziert GPL Lizenz Hobbyprojekt",
         text="<p>Quittly ist ein Hobbyprojekt für <b>Kleinunternehmer in Österreich</b> mit Einnahmen-Ausgaben-Rechnung. Der Code "
              "ist großteils mit Hilfe von KI entstanden. Nicht dabei sind:</p><ul><li>Rechnungen mit Umsatzsteuer, Vorsteuer und "
              "Umsatzsteuervoranmeldung</li><li>Reverse Charge und Zusammenfassende Meldung</li><li>doppelte Buchhaltung und Bilanz</li><li>Registrierkasse</li><li>Lohnverrechnung</li>"
              "<li>Änderungsprotokoll für Buchungen</li><li>Berechnung deiner Einkommensteuer</li><li>Regeln anderer Länder</li></ul>"
              "<p><b>Keine Steuerberatung, ohne Gewähr.</b> Prüfe die Zahlen, bevor du sie abgibst. Das Programm ist nicht "
              "zertifiziert.</p><p>Lizenz: GNU General Public License 3.0. Du darfst Quittly frei nutzen, ändern und weitergeben. "
              "Geänderte Fassungen, die du weitergibst, müssen ebenfalls offen sein.</p>",
         beispiel="", quittly="", gesetz="",
         links=[("Quittly auf GitHub", "https://github.com/JakobTraxler/Quittly"),
                ("Lizenztext", "https://github.com/JakobTraxler/Quittly/blob/main/LICENSE")]),
]
