"""Prüft die Mail-Leiste mit dem Browser des Systems (nur Testseiten, nichts Echtes)."""
import os, sys, time, threading, tempfile, json, traceback
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.getcwd())
AUS = Path(os.environ.get("AUS", "bt_out")); AUS.mkdir(exist_ok=True)
import faulthandler; faulthandler.enable(); faulthandler.dump_traceback_later(400, exit=True)
SEITE = """<!doctype html><meta charset=utf-8><title>Testmail</title><link rel=icon href=/i.png><body style='font-family:sans-serif'>
<h2>Testmail äöü €</h2><input id=t style='position:absolute;left:20px;top:90px;width:300px;height:30px'>
<div contenteditable id=k style='margin-top:90px;height:80px;border:1px solid #999'>Hallo, das ist ein Tset</div><input type=file id=f><p id=a></p>
<button id=s aria-label=Senden>Senden</button><a id=neu href=/zwei target=_blank>Tab</a> <a id=dl href=/rechnung>Laden</a>
<iframe src=/rahmen width=300 height=80></iframe>
<script>window.gesendet=0;f.onchange=()=>{a.textContent=f.files[0].name+' '+f.files[0].size};s.onclick=()=>{gesendet++}</script>"""
class H(BaseHTTPRequestHandler):
    def do_GET(s):
        p = s.path; t, b, x = "text/html; charset=utf-8", SEITE.encode(), []
        if p.startswith("/zwei"): b = b"<title>Zweite</title>zwei<script>document.cookie='c=1;max-age=9999'</script>"
        elif p == "/rahmen": b = b"<p>Rahmen</p><script>window.inrahmen=1</script><iframe src=/innen></iframe>"
        elif p == "/innen": b = b"<script>window.innen=1</script>innen"
        elif p == "/rechnung": t, b, x = "application/pdf", b"%PDF-1.4 test", [("Content-Disposition", 'attachment; filename="Beleg 1.pdf"')]
        elif p == "/i.png": t, b = "image/png", Path("app/assets/icon.png").read_bytes()
        s.send_response(200); s.send_header("Content-Type", t); s.send_header("Content-Length", str(len(b)))
        for k, v in x: s.send_header(k, v)
        s.end_headers(); s.wfile.write(b)
    def log_message(s, *a): pass
srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
U = f"http://127.0.0.1:{srv.server_address[1]}"
from PySide6.QtCore import Qt, QCoreApplication, QUrl
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QDockWidget, QLineEdit
QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
app = QApplication([]); app.setApplicationName("QuittlyTest"); app.setOrganizationName("QuittlyTest")
from app import mailpanel as M, webansicht as W
print("Klasse", W.klasse().__module__, flush=True)
OK = [0, 0]
def ist(t, x, e=True):
    g = x == e; OK[0 if g else 1] += 1; print("OK  " if g else "FEHL", t, "" if g else (x, e), flush=True)
def pump(s=.3):
    t = time.time()
    while time.time() - t < s: app.processEvents(); time.sleep(.01)
def bis(f, s=25):
    t = time.time()
    while time.time() - t < s:
        app.processEvents(); time.sleep(.01)
        try:
            if f(): return True
        except Exception: pass
    return False
def js(v, c):
    r = []; v.js(c, r.append); bis(lambda: r, 15); return r[0] if r else "KEINE ANTWORT"
def foto(n):
    pump(.6); app.primaryScreen().grabWindow(0).save(str(AUS / f"{n}.png"))
class DB:
    def setting(s, k, d=""): return d
class Main(QMainWindow):
    db = DB()
    def import_any(s, x): pass
tmp = Path(tempfile.mkdtemp()); (tmp / "dl").mkdir(); M.download_dir = lambda: tmp / "dl"
pdf = tmp / "RE-20260001.pdf"; pdf.write_bytes(b"%PDF-1.4 " + b"x" * 5000)
M.save_accounts([{"name": "Test", "url": U + "/start"}])
w = Main(); feld = QLineEdit(); w.setCentralWidget(feld); w.resize(1200, 750); w.move(20, 20); w.show(); w.raise_(); w.activateWindow(); pump(.5)
try:
    M.toggle(w); p = w._mail_dock.widget(); v = p.tabs.widget(0)
    ist("Seite geladen", bis(lambda: js(v, "document.title") == "Testmail", 60)); ist("Umlaute", js(v, "document.querySelector('h2').textContent"), "Testmail äöü €")
    ist("Adresszeile", p.addr.text(), U + "/start"); ist("Zahl", js(v, "1+1"), 2); ist("Liste", js(v, "JSON.stringify([1,'ä'])"), '[1,"ä"]')
    ist("JS-Fehler stört nicht", js(v, "gibtsnicht.x") in (None, ""))
    ist("Rahmen", bis(lambda: len(v.rahmen()) >= 3), True); r = []; [v.js_in(f, "[window.inrahmen||0, window.innen||0].join()", r.append) for f in v.rahmen()]; bis(lambda: len(r) >= 3); ist("JS in Rahmen", sorted(map(str, r))[:3], ["0,0", "0,1", "1,0"])
    foto("1_offen")
    # neuer Tab
    n = p.tabs.count(); v.js("document.getElementById('neu').click()"); ist("neuer Tab", bis(lambda: p.tabs.count() == n + 1)); z = p.tabs.widget(n)
    ist("Tab-Titel", bis(lambda: p.tabs.tabText(n) == "Zweite")); ist("Tab-Adresse", bis(lambda: z.url().toString() == U + "/zwei"))
    z.setUrl(QUrl(U + "/zwei?b")); ist("zurück geht", bis(lambda: z.kann_zurueck())); z.back(); ist("zurück", bis(lambda: z.url().toString() == U + "/zwei")); ist("vor geht", bis(lambda: z.kann_vor()))
    ist("Knopf vor", bis(lambda: p.b_fwd.isEnabled())); p.close_tab(n); ist("Tab zu", p.tabs.count(), n); pump(.5)
    # kleines Fenster
    p.tabs.setCurrentIndex(0); v.js("window.pop=window.open('/zwei','x','width=400,height=300')"); ist("kleines Fenster", bis(lambda: len(p.helfer.popups) == 1)); d = p.helfer.popups[0]
    ist("Fenstertitel", bis(lambda: d.windowTitle() == "Zweite")); foto("2_fenster"); ist("Verbindung zum Fenster", js(v, "pop.document.title"), "Zweite"); v.js("pop.close()"); ist("Seite schließt Fenster", bis(lambda: not p.helfer.popups))
    # Download
    v.js("document.getElementById('dl').click()"); ist("Download", bis(lambda: p.files.count() == 1)); ist("Datei", [(f.name, f.read_bytes()) for f in (tmp / "dl").iterdir()], [("Beleg 1.pdf", b"%PDF-1.4 test")])
    # Mail mit PDF
    M.compose_url = lambda *a: U + "/mail"
    p.compose("a@b.c", "B", "T", pdf); c = p.compose_view; ist("PDF angehängt", bis(lambda: p.cbar.da, 40)); ist("richtige Datei", js(c, "document.getElementById('a').textContent"), f"RE-20260001.pdf {pdf.stat().st_size}")
    ist("genau einmal", js(c, "document.getElementById('f').files.length"), 1); foto("3_mail"); ist("Hinweis", "PDF ist angehängt" in p.cbar.st.text())
    # Warnung ohne PDF
    fragen = []; p.helfer.frage = lambda a, t: (fragen.append(t), False)[1]
    c.js("document.getElementById('a').textContent=''"); ist("fehlt erkannt", bis(lambda: not p.cbar.da)); ist("Wache an", bis(lambda: js(c, "!!window.__quittlyFehlt")))
    c.js("setTimeout(()=>document.getElementById('s').click(),50)"); ist("Rückfrage", bis(lambda: fragen)); ist("nicht gesendet", js(c, "gesendet"), 0)
    p.helfer.frage = lambda a, t: (fragen.append(t), True)[1]; c.js("setTimeout(()=>document.getElementById('s').click(),50)"); ist("zweite Rückfrage", bis(lambda: len(fragen) == 2)); ist("gesendet", bis(lambda: js(c, "gesendet") == 1))
    p.cbar.done(); m = []; p.helfer.meldung = lambda a, t: m.append(t); c.js("setTimeout(()=>alert('Hallo'),20)"); ist("alert", bis(lambda: m == ["Hallo"])); p.helfer.eingabe = lambda a, t, vor: "Jakob"; c.js("setTimeout(()=>{window.e=prompt('Name','x')},20)"); ist("prompt", bis(lambda: js(c, "window.e") == "Jakob"))
    # zuklappen, abdocken
    p.fold(True); pump(.4); foto("4_zu"); p.fold(False); pump(.4); ist("nach Aufklappen", js(c, "document.title"), "Testmail")
    D = w._mail_dock; D.setFloating(True); pump(1.2); ist("abgedockt lebt", bis(lambda: js(c, "document.title") == "Testmail", 30)); foto("5_frei"); D.setFloating(False); pump(1.2); ist("angedockt lebt", bis(lambda: js(c, "document.title") == "Testmail", 30))
    ist("Größe passt", bis(lambda: abs(js(c, "innerWidth") - c.width()) <= 25)); foto("6_wieder_da")
    # Tastatur und Maus echt
    if sys.platform == "win32":
        import ctypes
        u = ctypes.windll.user32
        def klick(x, y): u.SetCursorPos(int(x), int(y)); pump(.1); u.mouse_event(2, 0, 0, 0, 0); u.mouse_event(4, 0, 0, 0, 0); pump(.5)
        def tippe(t, strg=False):
            if strg: u.keybd_event(0x11, 0, 0, 0)
            for x in t: u.keybd_event(ord(x), 0, 0, 0); u.keybd_event(ord(x), 0, 2, 0); pump(.05)
            if strg: u.keybd_event(0x11, 0, 2, 0)
            pump(.4)
        g = c.mapToGlobal(c.rect().topLeft()); dpr = c.devicePixelRatioF()
        klick((g.x() + 60) * dpr, (g.y() + 105) * dpr); tippe("ABC"); ist("Tippen in der Seite", js(c, "t.value"), "abc")
        a = p.addr.mapToGlobal(p.addr.rect().center()); klick(a.x() * dpr, a.y() * dpr); p.addr.selectAll(); tippe("XY"); ist("Tippen in der Adresszeile", p.addr.text(), "xy"); ist("Seite bekommt nichts", js(c, "t.value"), "abc")
        klick((g.x() + 60) * dpr, (g.y() + 105) * dpr); tippe("D"); ist("wieder in der Seite", js(c, "t.value").count("d"), 1); n = p.tabs.count(); tippe("T", True); ist("Strg+T in der Seite", p.tabs.count(), n + 1); foto("7_tasten")
        tippe("Q"); ist("danach Adresszeile", p.addr.text(), "q")
    # Abmelden, Zuverlässigkeit
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes); p.reset_login(); ist("Anmeldung zurücksetzen", bis(lambda: js(p.tabs.widget(0), "document.title") == "Testmail", 40))
    for i in range(6): q = p.new_tab(U + "/zwei"); pump(.15); p.close_tab(p.tabs.indexOf(q))
    ist("schnell öffnen und schließen", bis(lambda: js(p.tabs.widget(0), "1+1") == 2))
    # Karte
    from app import routemap as R
    bild = Path("app/assets/icon.png").read_bytes(); R.fetch_tile = lambda *a: bild
    k = R.RouteMap(); k.resize(600, 420); k.show(); k.show_route(dict(km=12.3, minutes=20, line=[[48.3, 14.28], [48.4, 14.4]], points=[(48.3, 14.28, "A"), (48.4, 14.4, "B")]))
    ist("Karte", bis(lambda: k.ready)); ist("Route", bis(lambda: "12,3 km" in str(js(k.view, "document.getElementById('chip').textContent")))); ist("Kartenbilder", bis(lambda: js(k.view, "document.querySelectorAll('.leaflet-tile-loaded').length") > 3)); foto("8_karte")
except Exception:
    OK[1] += 1; traceback.print_exc()
print("ERGEBNIS", OK, flush=True)
w.close(); pump(.3); app.quit()
threading.Timer(15, lambda: (print("BEENDEN HÄNGT", flush=True), os._exit(3))).start()
from PySide6.QtCore import QTimer; QTimer.singleShot(200, app.quit); app.exec(); print("beendet", flush=True); os._exit(0 if not OK[1] else 1)
