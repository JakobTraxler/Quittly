"""Prüft das fertig gebaute Programm: Sind nach dem Verschlanken noch alle Bausteine da? Aufruf: Quittly --bautest ergebnis.txt
Läuft beim automatischen Bau unter Windows und auf dem Mac. Ohne „ALLES OK“ wird nichts veröffentlicht."""
import importlib
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

MODULE = ("abgleich auswahllisten backup bildlesen bildvorlage changelog core datefield dialogs dnd docops erkennung export files_tab "
          "folder_browser freilayout handybelege hilfe hotkeys icons imaging importer importfenster jobcal jobs kalkulation ki kiarbeit "
          "kontostand kundenakte listfilter mailfenster mailpanel main_window menueband nummern nummernformat pdf_rechnung preview "
          "rechtsklick routemap sevdesk rechtschreibung webansicht spalten tablekit tabs testkopie theme timer tutorial tutorial_daten updater vault vorlagen vorlageneditor vorlagenimport "
          "wiki wiki_daten").split()


def lauf(ausgabe):
    zeilen, gut = [], True
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")

    def pruefe(name, fn):
        nonlocal gut
        try:
            zeilen.append(f"ok    {name}: {fn() or ''}")
        except BaseException as e:  # noqa: BLE001
            gut = False
            zeilen.append(f"FEHLT {name}: {e!r}\n{traceback.format_exc()}")
        Path(ausgabe).write_text("\n".join(zeilen) + "\n", encoding="utf-8")

    from PySide6.QtCore import Qt, QUrl
    from PySide6.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv[:1])
    tmp = Path(tempfile.mkdtemp())

    def warte(fertig, s=60):
        t = time.time()
        while not fertig() and time.time() - t < s:
            app.processEvents()
            time.sleep(0.02)
        if not fertig():
            raise TimeoutError(f"nach {s} Sekunden keine Antwort")

    def module():
        for m in MODULE:
            importlib.import_module("app." + m)
        return f"{len(MODULE)} Module"

    def pakete():
        for m in ("openpyxl", "pypdf", "pdfminer.high_level", "segno", "cryptography.fernet"):
            importlib.import_module(m)
        from . import rechtschreibung as R
        assert R.buch.laden() and R.buch.kennt("Hochzeitsreportage") and not R.buch.kennt("Rechnugn"), "Wörterbuch"
        return "openpyxl, pypdf, pdfminer, segno, cryptography, Wörterbuch"

    def rechnung():
        """Rechnung als PDF erzeugen, wieder lesen und als Bild zeichnen."""
        from PySide6.QtCore import QSize
        from PySide6.QtPdf import QPdfDocument

        from .core import Database
        from .erkennung import lesen
        from .pdf_rechnung import render_document_pdf
        db = Database(tmp / "daten")
        did = db.run("INSERT INTO documents(typ, nummer, datum, empfaenger, status) VALUES('Rechnung','RE-1','2026-12-01','Test GmbH','Offen')")
        db.run("INSERT INTO document_items(document_id, beschreibung, menge, preis) VALUES(?,?,?,?)", (did, "Fotografie", 1, 100))
        f = tmp / "re.pdf"
        render_document_pdf(db, did, f)
        text = lesen(f).text
        assert "RE-1" in text and "100,00" in text, text[:200]
        d = QPdfDocument()
        d.load(str(f))
        assert d.pageCount() == 1 and not d.render(0, QSize(400, 560)).isNull()
        return f"{f.stat().st_size} Byte"

    def browser():
        """Karte im Browser des Systems: Seite laden, JavaScript ausführen, Kartenbilder da?"""
        from . import routemap, webansicht
        assert webansicht.vorhanden(), "kein Browser im System"
        bild = (routemap.ASSETS.parent / "icon.png").read_bytes()
        routemap.fetch_tile = lambda *a: bild                    # ohne Internet
        m, erg = routemap.RouteMap(), []
        m.resize(500, 400)
        m.show()
        m.show_pin(48.3, 14.3, "Linz")
        warte(lambda: m.ready)
        t = time.time()
        while not (erg and erg[-1] and not erg[-1].endswith(" 0")) and time.time() - t < 60:
            m.view.js("L.version + ' Zoom ' + map.getZoom() + ' Bilder ' + document.querySelectorAll('.leaflet-tile-loaded').length", erg.append)
            n = len(erg)
            warte(lambda: len(erg) > n - 1 and erg)
            for _ in range(15):
                app.processEvents()
                time.sleep(0.02)
        assert erg and erg[-1] and " Zoom 14 " in erg[-1] and not erg[-1].endswith(" 0"), erg[-1:]
        m.close()
        return f"{type(m.view).__module__}, Leaflet {erg[-1]}"

    def medien():
        from PySide6.QtMultimedia import QMediaPlayer
        from PySide6.QtMultimediaWidgets import QVideoWidget
        QVideoWidget()
        p = QMediaPlayer()
        return "Spieler " + str(p.isAvailable())

    def bilder():
        from PySide6.QtGui import QImageReader

        from .icons import icon
        da = {bytes(x).decode() for x in QImageReader.supportedImageFormats()}
        assert {"jpg", "png", "webp", "tiff", "svg"} <= da, da
        assert not icon("mail").pixmap(20, 20).isNull()
        return ", ".join(sorted(da))

    def anleitungen():
        from .tutorial import bild
        from .tutorial_daten import ANLEITUNGEN
        fehlt = [a["id"] for a in ANLEITUNGEN if a["bild"] and not bild(a["bild"])]
        assert not fehlt, fehlt
        return f"{len(ANLEITUNGEN)} mit Bildern"

    for n, fn in (("Module", module), ("Pakete", pakete), ("Rechnung", rechnung), ("Bilder", bilder), ("Anleitungen", anleitungen), ("Medien", medien), ("Browser", browser)):
        pruefe(n, fn)
    zeilen.append("ALLES OK" if gut else "NICHT IN ORDNUNG")
    Path(ausgabe).write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    os._exit(0 if gut else 1)
