"""Das kleine i: kurze Erklärung neben einer Überschrift oder einem Feld.

Drüberfahren zeigt sie, ein Klick hält sie offen. Immer gleich aufgebaut: was es macht, wann du es brauchst, ein Beispiel
und bei Steuerthemen der Link ins Steuer-Wiki. Warnungen gehören NICHT hierher, die bleiben sichtbar."""
import html
import weakref

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (QDialog, QFrame, QGroupBox, QHBoxLayout, QLabel, QStyle, QStyleOptionGroupBox, QTextBrowser,
                               QToolButton, QVBoxLayout, QWidget)

from . import theme as T

AN = True                       # Einstellungen → Darstellung („Kleines i anzeigen“)
_knoepfe = weakref.WeakSet()


def _h(titel, was, wann="", beispiel="", wiki=""):
    return dict(titel=titel, was=was, wann=wann, beispiel=beispiel, wiki=wiki)


HILFE = {
    # ------------------------------------------------ Kalkulation
    "nachkalkulation": _h(
        "Nachkalkulation", "Vergleicht, was du geplant hast, mit dem, was es wirklich war. „Tatsächlich“ startet mit den geplanten "
        "Positionen. Du kannst alles ändern, ergänzen und entfernen oder die Zeiten vom Auftrags-Timer holen. Beim Speichern "
        "landen die Stunden im Auftrag. Der Plan ändert sich dabei nicht.",
        "Nach dem Auftrag, um zu sehen, ob der Preis gepasst hat. „Echte Werte übernehmen“ ändert die Kalkulation nur für die "
        "nächsten Angebote.", "Geplant 10 Std, gebraucht 13 Std: Aus 73 € Stundenlohn werden 56 €."),
    "stundensaetze": _h(
        "Stundensätze", "Was eine Stunde je Tätigkeit kostet. „Deckt deine Kosten?“ vergleicht mit dem Mindestsatz rechts. Der gilt, wenn du alle Stunden verrechnest, auch Bearbeitung und Fahrt. Verrechnest du nur die Zeit vor Ort, zählt der zweite, höhere Wert rechts. Kalkulationen schlagen den Satz vor, und der Timer im Auftrag "
        "rechnet damit den Wert deiner Arbeit aus. Der erste Eintrag ist der Standard-Satz.",
        "Einmal am Anfang, danach wenn du deine Preise änderst.", "Shooting 90 €, Bildbearbeitung 60 €."),
    "abnutzung": _h(
        "Abnutzung pro Einsatz", "Was dein Equipment pro Auftrag an Wert verliert: Wert ÷ Nutzungsdauer ÷ Einsätze pro Jahr. Die "
        "Geräte kommen aus dem Bereich Equipment. Das ist nur für deine Preise und hat mit der Abschreibung in der Steuer nichts "
        "zu tun.", "Wenn dein Preis auch das nächste Gerät mitbezahlen soll. In der Kalkulation hakst du an, was du mitnimmst.",
        "Kamera 2.400 € ÷ 5 Jahre ÷ 40 Einsätze = 12 € pro Auftrag."),
    "fixkosten": _h(
        "Fixkosten", "Alles, was unabhängig von einzelnen Aufträgen anfällt, zum Beispiel Versicherung, Software, Website oder "
        "SVS. Equipment gehört nicht dazu, das steckt schon in der Abnutzung.",
        "Damit jeder Auftrag seinen Anteil mitträgt. Der Mindestsatz rechts enthält sie schon, in Kalkulationen kommen sie deshalb nur auf Wunsch extra dazu.", "1.200 € im Jahr ÷ 40 Aufträge = 30 € pro Auftrag."),
    "mindestsatz": _h(
        "Was soll dir bleiben?", "Der Betrag, den du pro Arbeitsstunde für dich haben willst, nachdem Fixkosten und Equipment "
        "bezahlt sind. Einkommensteuer und Sozialversicherung gehen davon noch weg.",
        "Damit rechnet Quittly aus, was du mindestens verlangen musst. Lieber in Monaten gedacht? Stell auf „pro Monat“ um.",
        "35 € für dich + 3 € Fixkosten + 2 € Equipment = 40 € pro Arbeitsstunde."),
    "arbeitsmenge": _h(
        "Wie viel arbeitest du?", "Zähl alle Stunden, auch die am PC und fürs Vorbereiten. Aus der Menge verteilt Quittly deine "
        "Fixkosten und rechnet aus, was die Zeit vor Ort kosten muss, wenn du nur die verrechnest.",
        "Grobe Werte genügen. Hast du schon Aufträge und Zeiten erfasst, siehst du daneben einen Vorschlag.",
        "4 Std Shooting und 6 Std Bearbeitung sind 10 Std pro Auftrag."),
    "grundpreis": _h(
        "Grundpreis", "Ein fixer Preis für die ersten Stunden, danach zahlt der Kunde pro Stunde. Er ist zugleich dein "
        "Mindestpreis: Auch wer kürzer bucht, zahlt den Grundpreis.",
        "Wenn sich kurze Aufträge sonst nicht lohnen. Auf der Rechnung stehen Grundpreis und weitere Stunden getrennt.",
        "100 € für die erste Stunde, danach 60 €: 3 Stunden kosten 220 €."),
    # ------------------------------------------------ Buchungen & Equipment
    "privatanteil": _h(
        "Privatanteil", "Der Teil einer Ausgabe, den du privat nutzt. Abgesetzt wird nur der Rest.",
        "Nur bei Dingen, die du auch privat verwendest, zum Beispiel Handy oder Internet.",
        "Handyrechnung 30 €, Privatanteil 40 %: Abgesetzt werden 18 €.", "privatanteil"),
    "gwg": _h(
        "Kaufpreis und GWG", "Geräte bis 1.000 € heißen geringwertige Wirtschaftsgüter und zählen sofort zur Gänze als Ausgabe. "
        "Teurere Geräte schreibt Quittly automatisch über die Nutzungsdauer ab.",
        "Passiert von selbst, sobald Kaufpreis und Kategorie stimmen.", "Objektiv um 850 €: im Kaufjahr voll abgesetzt.", "gwg"),
    "afa": _h(
        "Nutzungsdauer (AfA)", "Über so viele Jahre wird ein teureres Gerät abgeschrieben. Jedes Jahr zählt ein gleicher Teil als "
        "Ausgabe. Kaufst du erst in der zweiten Jahreshälfte, zählt im ersten Jahr nur der halbe Betrag.",
        "Bei Geräten über 1.000 €.", "Kamera 3.000 €, 5 Jahre: 600 € pro Jahr.", "afa"),
    "kennzahlen": _h(
        "Kategorien und Kennzahlen", "Jede Kategorie gehört zu einer Kennzahl der Beilage E1a. Der Export zählt damit zusammen, "
        "was du bei FinanzOnline in welches Feld schreibst. Kategorien mit „Equipment …“ legen das Gerät im Bereich Equipment an, "
        "„Privat …“ zählt nie zum Gewinn.",
        "Nur ändern, wenn du eigene Kategorien anlegst. Name oder Kennzahl änderst du per Doppelklick.",
        "Reparaturen an Geräten gehören zu 9230.", "e1a"),
    "regeln": _h(
        "Automatische Regeln", "Kommt der Suchtext in einem Umsatz vor, bekommt die Buchung automatisch die Kategorie. Das passiert "
        "beim Import und mit „Jetzt anwenden“.",
        "Für alles, was regelmäßig kommt. Am schnellsten: Rechtsklick auf eine Buchung → „Regel aus dieser Buchung“.",
        "Suchtext „Adobe“ → Kategorie Software."),
    "gutschrift": _h(
        "Gutschrift zuordnen", "Bekommst du Geld für etwas zurück, das du gekauft hast, gehört es zu dieser Ausgabe. Quittly senkt "
        "dann die richtige Kategorie. Bei Equipment sinkt der Anschaffungspreis und damit die Abschreibung.",
        "Bei Rückgabe, Preisnachlass oder wenn dir z. B. die SVS etwas zurückzahlt. Findest du die Ausgabe nicht, wähl einfach die "
        "Kategorie.", "Kamera um 2.000 € zurückgegeben, 2.000 € zurückbekommen: Es bleibt nichts abzusetzen.", "afa"),
    "fixhaken": _h(
        "Fixkosten", "Kosten, die auch ohne Auftrag anfallen, zum Beispiel Versicherung, Software oder Website. Der Haken ändert "
        "nichts an der Steuer.", "Quittly rechnet daraus den Vorschlag für die Fixkosten in der Kalkulation aus.",
        "Adobe-Abo 12 × 24 €: 288 € Fixkosten im Jahr."),
    # ------------------------------------------------ Geld
    "startkapital": _h(
        "Startkapital", "Geld, das schon vor der ersten Buchung am Konto war. Es ist keine Einnahme und zählt nie zu Gewinn oder "
        "Steuer.", "Einmal am Anfang, damit der Kontostand stimmt. Am einfachsten über „Mit echtem Kontostand abgleichen“.",
        "Am 1. Jänner waren 1.500 € am Konto: Startkapital 1.500 €."),
    "kontostand": _h(
        "Kontostand abgleichen", "Du gibst ein, was die Bank anzeigt. Quittly rechnet daraus das Startkapital aus. Buchungen "
        "ändern sich dabei nicht, private Buchungen zählen nicht mit.",
        "Am Anfang und wenn der Kontostand nicht stimmt. Kommt später wieder eine Abweichung dazu, fehlt meist eine Buchung oder "
        "eine ist doppelt.", "Bank 2.300 €, Buchungen ergeben 800 €: Startkapital 1.500 €."),
    "zaehltzu": _h(
        "Zählt zu", "Legt fest, ob Buchungen mit dieser Zahlungsart im Kontostand (Bank) oder in der Kassa (Bar) landen.",
        "Wenn du eigene Zahlungsarten anlegst.", "PayPal, das aufs Konto ausgezahlt wird: zählt zu Bank."),
    "layout": _h(
        "Eigenes Layout", "Der Layout-Editor funktioniert wie Word: oben Schrift und Farbe wählen, unter „Einfügen“ Textfeld, Bild oder Logo dazunehmen. "
        "Doppelklick in einen Text zum Schreiben, Ziehen zum Verschieben. Angaben wie ‹Nummer› füllt Quittly auf jeder Rechnung selbst aus.",
        "Wenn dir die fertigen Stile nicht reichen. Die mitgelieferten Vorlagen bleiben unverändert, du arbeitest immer auf einer "
        "Kopie. Über „+ Neu → Aus einer vorhandenen Rechnung“ baut Quittly eine vorhandene Rechnung als Vorlage nach.",
        "Logo nach links ziehen, Farbbalken oben einfügen, Schrift auf Georgia stellen."),
    "import": _h(
        "Importieren", "Ein Fenster für alles: Kontoauszug, Rechnungen, Belege, Fotos, Excel. Quittly liest die Dateien, vergleicht "
        "sie mit dem, was schon da ist, und schlägt etwas vor: neue Buchung, an eine Buchung hängen oder nichts tun, weil es schon "
        "vorhanden ist. Übernommen wird nur, was angehakt ist.",
        "Am besten einmal im Monat: zuerst den Kontoauszug, dazu alle Belege. Dann finden die Belege ihre Buchung von selbst. Vor "
        "jedem Import merkt sich Quittly den Stand, damit du ihn zurücknehmen kannst.",
        "20 Belege und den Kontoauszug hineinziehen, Vorschläge durchsehen, „übernehmen“."),
    "ki": _h(
        "KI-Erkennung", "Freiwillig. Eine kleine KI auf deinem Computer liest Belege genauer, vor allem schlechte Fotos und fremde "
        "Rechnungen. Ohne KI liest Quittly Belege auch, aber einfacher.",
        "Wenn dir die normale Erkennung zu oft danebenliegt und dein Computer genug Leistung und rund 9 GB Platz hat. Die Belege "
        "bleiben auf deinem Computer. Die KI schlägt nur vor. Handy-Belege liest sie im Hintergrund vor, und beim Kontoauszug macht sie "
        "aus dem Banktext lesbare Namen mit Kategorie.", "Zerknitterter Kassenbon als Foto: Die KI findet Händler, Datum und "
        "Betrag, du bestätigst."),
    "handybelege": _h(
        "Handy-Belege", "Du scannst oder fotografierst Belege in einen Ordner deiner Cloud, zum Beispiel OneDrive, iCloud, Google "
        "Drive oder Dropbox. Quittly schaut dort nach und meldet sich, sobald etwas Neues da ist.",
        "Für Belege unterwegs. Es gehen PDFs und Bilder.", "Tankbeleg fotografieren, am PC auf „Eintragen“ klicken, fertig."),
    # ------------------------------------------------ Rechnungen
    "nummernformat": _h(
        "Nummernformat", "Legt fest, wie Rechnungs- oder Angebotsnummern aussehen. Die Nummer wird erst beim Fertigstellen fix "
        "vergeben. Bestehende Nummern ändern sich nie.",
        "Am Anfang, oder wenn du von einem anderen Programm umsteigst und dort weiterzählen willst.",
        "RE-2027-001, RE-2027-002 …", "nummern"),
    "storno": _h(
        "Stornieren und Korrigieren", "Stornieren macht eine Rechnung ungültig, sie bleibt mit ihrer Nummer erhalten. Korrigieren "
        "storniert sie und legt gleich eine neue Fassung mit neuer Nummer an, die du ändern kannst.",
        "Stornieren, wenn die Rechnung wegfällt. Korrigieren, wenn etwas falsch war, etwa Betrag oder Adresse. Beides findest du "
        "im Rechtsklick auf die Rechnung.", "RE-2027-004 hat den falschen Betrag → Korrigieren → RE-2027-005.", "nummern"),
    # ------------------------------------------------ Allgemein
    "privatmodus": _h(
        "Privatmodus", "Zeigt zusätzlich deine privaten Einnahmen und Ausgaben. Was du dabei neu einträgst, wird als privat "
        "markiert. In Gewinn, E1a und andere Steuer-Exporte kommt Privates nie.",
        "Wenn du mit Quittly auch deine privaten Finanzen im Blick haben willst. Ein- und ausschalten: aufs Logo klicken.",
        "Miete und Einkauf privat eintragen: Dein Firmengewinn bleibt gleich."),
}


def als_text(key, fest):
    """Erklärung als HTML. fest=True: Fenster bleibt offen, Links sind anklickbar."""
    e = HILFE[key]
    grau = T.d("#6b7280")

    def block(t, s):
        return (f"<p style='margin-top:8px; margin-bottom:0'><span style='color:{grau}; font-weight:600'>{t}</span><br>"
                f"{html.escape(s)}</p>") if s else ""
    out = (f"<p style='margin:0; font-size:14px'><b>{html.escape(e['titel'])}</b></p>"
           f"<p style='margin-top:4px; margin-bottom:0'>{html.escape(e['was'])}</p>"
           + block("Wann brauchst du das?", e["wann"]) + block("Beispiel", e["beispiel"]))
    if e["wiki"] and fest:
        out += f"<p style='margin-top:10px; margin-bottom:0'><a href='wiki:{e['wiki']}'>Mehr im Steuer-Wiki</a></p>"
    elif e["wiki"]:
        out += f"<p style='margin-top:10px; margin-bottom:0; color:{grau}'>Klick aufs i: offen halten, mit Link ins Steuer-Wiki</p>"
    return out


class _Blase(QFrame):
    def __init__(self, knopf, key, fest):
        super().__init__(knopf, Qt.Popup if fest else Qt.ToolTip)
        self.setAttribute(Qt.WA_DeleteOnClose)
        if not fest:
            self.setAttribute(Qt.WA_ShowWithoutActivating)
            self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setObjectName("hilfeBlase")
        self.setStyleSheet(f"QFrame#hilfeBlase {{ background:{T.d('#ffffff')}; border:1px solid {T.d('#d1d5db')}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 14)
        l = QLabel(als_text(key, fest))
        l.setTextFormat(Qt.RichText)
        l.setWordWrap(True)
        l.setFixedWidth(340)
        l.linkActivated.connect(self._link)
        lay.addWidget(l)
        self._eltern = knopf.window()
        self.adjustSize()
        self._platzieren(knopf)

    def _platzieren(self, knopf):
        p = knopf.mapToGlobal(QPoint(0, knopf.height() + 4))
        schirm = QGuiApplication.screenAt(p) or knopf.screen()
        g = schirm.availableGeometry()
        if p.y() + self.height() > g.bottom():
            p.setY(knopf.mapToGlobal(QPoint(0, 0)).y() - self.height() - 4)
        self.move(max(g.left() + 4, min(p.x(), g.right() - self.width() - 4)), max(p.y(), g.top() + 4))

    def _link(self, url):
        eltern, eid = self._eltern, url.split(":", 1)[1]
        self.close()
        QTimer.singleShot(0, eltern, lambda: WikiFenster(eid, eltern).exec())


class InfoKnopf(QToolButton):
    """Kleines graues i im Kreis."""

    def __init__(self, key, parent=None):
        super().__init__(parent)
        self.key = key
        self._blase = None
        self.setFixedSize(18, 18)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("Erklärung: " + HILFE[key]["titel"])
        self._warten = QTimer(self)
        self._warten.setSingleShot(True)
        self._warten.setInterval(250)
        self._warten.timeout.connect(lambda: self._zeigen(False))
        self.clicked.connect(lambda *_: self._zeigen(True))
        if not AN:
            self.hide()
        _knoepfe.add(self)

    def sizeHint(self):
        return QSize(18, 18)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QColor(T.accent() if self.underMouse() else T.d("#9ca3af"))
        p.setPen(QPen(c, 1.3))
        p.drawEllipse(QRectF(2, 2, 14, 14))
        p.setPen(QPen(c, 1.7, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(9, 8.4), QPointF(9, 12.2))
        p.drawPoint(QPointF(9, 5.7))
        p.end()

    def _zu(self):
        b, self._blase = self._blase, None
        if b is not None:
            try:
                b.close()
            except RuntimeError:            # Fenster gibt es nicht mehr
                pass

    def _zeigen(self, fest):
        self._warten.stop()
        self._zu()
        if not fest and not self.underMouse():
            return
        b = _Blase(self, self.key, fest)
        if not fest:
            self._blase = b
        b.show()

    def enterEvent(self, e):
        super().enterEvent(e)
        self._warten.start()
        self.update()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self._warten.stop()
        self._zu()
        self.update()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._warten.stop()
        self._zu()


class InfoBox(QGroupBox):
    """Gruppe mit kleinem i direkt neben der Überschrift."""

    def __init__(self, titel, key, parent=None):
        super().__init__(titel, parent)
        self.info = InfoKnopf(key, self)

    def _setzen(self):
        opt = QStyleOptionGroupBox()
        self.initStyleOption(opt)
        r = self.style().subControlRect(QStyle.CC_GroupBox, opt, QStyle.SC_GroupBoxLabel, self)
        self.info.move(r.right() + 5, max(r.center().y() - 8, 0))
        self.info.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._setzen()

    def showEvent(self, e):
        super().showEvent(e)
        self._setzen()


def mit_i(text, key):
    """Beschriftung mit kleinem i, z. B. für addRow(mit_i("Privatanteil", "privatanteil"), feld)."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(5)
    h.addWidget(text if isinstance(text, QWidget) else QLabel(text))
    h.addWidget(InfoKnopf(key))
    h.addStretch()
    return w


def anzeigen(an):
    """Alle i ein- oder ausblenden (wirkt sofort)."""
    global AN
    AN = bool(an)
    for k in list(_knoepfe):
        try:
            if k.parent() is not None:
                k.setVisible(AN)
        except RuntimeError:                # gehört zu einem schon geschlossenen Fenster
            pass


class WikiFenster(QDialog):
    """Ein Eintrag aus dem Steuer-Wiki im eigenen Fenster (geht auch, wenn gerade ein anderes Fenster offen ist)."""

    def __init__(self, eid, parent=None):
        super().__init__(parent)
        from .dialogs import dialog_footer
        self.setWindowTitle("Steuer-Wiki")
        self.resize(640, 620)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 10)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.setFrameShape(QFrame.NoFrame)
        self.view.document().setDocumentMargin(22)
        self.view.anchorClicked.connect(self._link)
        lay.addWidget(self.view, 1)
        lay.addWidget(dialog_footer([], "Schließen", self.accept))
        self._zeigen(eid)

    def _zeigen(self, eid):
        from .wiki import als_html
        from .wiki_daten import EINTRAEGE
        e = next((x for x in EINTRAEGE if x["id"] == eid), None)
        if e:
            self.view.setHtml(als_html(e))

    def _link(self, url):
        if url.scheme() == "wiki":
            self._zeigen(url.toString().split(":", 1)[1])
        else:
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(url)
