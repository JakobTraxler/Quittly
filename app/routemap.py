"""Karte + automatische Kilometer für das Fahrtenbuch.

Adresssuche: OpenStreetMap Nominatim · Route: OSRM · Karte: Leaflet mit OpenStreetMap-Kacheln.
Alles kostenlos, kein Account. Ohne Internet (oder ohne Browser im System) bleibt die km-Eingabe von Hand möglich.
"""
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QUrl, Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from . import theme as T
from . import webansicht

UA = "Quittly/0.14 (Desktop-Buchhaltung, Fahrtenbuch)"
ASSETS = Path(__file__).parent / "assets" / "leaflet"

def _get(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "de"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _nominatim(q, cc=None):
    p = {"q": q, "format": "jsonv2", "limit": 1}
    if cc:
        p["countrycodes"] = cc
    res = _get("https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(p))
    return (float(res[0]["lat"]), float(res[0]["lon"]), res[0].get("display_name", q)) if res else None


def _photon(q):
    """Zweiter Suchdienst (Komoot Photon) – verzeiht Tippfehler und ungewöhnliche Schreibweisen besser."""
    res = _get("https://photon.komoot.io/api/?" + urllib.parse.urlencode({"q": q, "limit": 1, "lang": "de"}))
    f = (res or {}).get("features") or []
    if not f:
        return None
    lon, lat = f[0]["geometry"]["coordinates"][:2]
    pr = f[0].get("properties", {})
    name = ", ".join(str(x) for x in (pr.get("name"), " ".join(str(y) for y in (pr.get("street"), pr.get("housenumber")) if y),
                                      " ".join(str(y) for y in (pr.get("postcode"), pr.get("city")) if y),
                                      pr.get("country")) if x)
    return float(lat), float(lon), name or q


def _varianten(text):
    """Schreibweisen, die nacheinander probiert werden: Original, ohne Tür/Stiege, nur PLZ + Ort."""
    t = " ".join(text.replace(";", ",").split())
    out = [t]
    # „Hauptstraße 5/3/12“, „Top 4“, „Stiege 2“, „Tür 3“ – kennt die Kartensuche nicht
    s = re.sub(r"(\d+[a-zA-Z]?)\s*/\s*[\w/]+", r"\1", t)
    s = re.sub(r"\b(Top|Stiege|Stg\.?|Tür|Whg\.?|Wohnung)\s*\d+\w*", "", s, flags=re.I)
    s = re.sub(r"\s*,\s*,", ",", s)
    s = re.sub(r"\s+,", ",", s).strip(" ,")
    if s != t:
        out.append(s)
    # „Straße 5 4020 Linz“ ohne Komma → Komma vor der PLZ einfügen
    k = re.sub(r"([^\s,])\s+(\d{4,5}\s+\D)", r"\1, \2", s)
    if k not in out:
        out.append(k)
    plz = re.search(r"\b\d{4,5}\s+[A-Za-zÄÖÜäöüß][\w .\-]*", s)
    if plz:
        out.append(("ORT", plz.group(0).strip(" ,")))
    return out


def geocode(text):
    """Adresse → (lat, lon, Anzeigename, nur_ort) oder None. Probiert mehrere Schreibweisen und zwei Dienste."""
    for v in _varianten(text):
        nur_ort = isinstance(v, tuple)
        q = v[1] if nur_ort else v
        for fn in (lambda: _nominatim(q, "at"), lambda: _photon(q + ", Österreich"),
                   lambda: _nominatim(q, "at,de,ch,it,cz,hu,si,sk"), lambda: _photon(q)):
            try:
                g = fn()
            except OSError:
                g = None
            if g:
                return g + (nur_ort,)
    return None


def route(points):
    """[(lat, lon), …] → (km, dauer_min, [[lat, lon], …]) über Straßen (Auto)."""
    coords = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)
    res = _get(f"https://router.project-osrm.org/route/v1/driving/{coords}?overview=full&geometries=geojson")
    if res.get("code") != "Ok" or not res.get("routes"):
        raise RuntimeError("Keine Route gefunden.")
    r = res["routes"][0]
    line = [[lat, lon] for lon, lat in r["geometry"]["coordinates"]]
    return r["distance"] / 1000.0, r["duration"] / 60.0, line


def short_name(display):
    """„Hauptplatz 1, Innere Stadt, Linz, Oberösterreich, 4020, Österreich“ → gekürzt für die Anzeige."""
    parts = [p.strip() for p in (display or "").split(",") if p.strip()]
    return ", ".join(parts[:3]) + (" …" if len(parts) > 3 else "")


def _online():
    try:
        _get("https://nominatim.openstreetmap.org/status?format=json", timeout=6)
        return True
    except Exception:  # noqa: BLE001
        return False


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(str)


class _Job(QRunnable):
    def __init__(self, addresses):
        super().__init__()
        self.addresses = addresses
        self.sig = _Signals()

    def run(self):
        try:
            found = []
            for a in self.addresses:
                g = geocode(a)
                if not g:
                    if not _online():
                        raise OSError
                    raise RuntimeError(f"Adresse nicht gefunden: „{a}“. Am besten so eingeben: "
                                       "„Straße Hausnummer, PLZ Ort“ (z. B. Hauptplatz 1, 4020 Linz) – "
                                       "oder die km von Hand eintragen.")
                found.append(g)
            if len(found) == 1:            # nur Ort anzeigen (Kunde/Auftrag ohne Startadresse)
                self.sig.done.emit(dict(km=None, minutes=None, line=[], points=[g[:3] for g in found],
                                        ungenau=[a for a, g in zip(self.addresses, found) if g[3]]))
                return
            km, minutes, line = route([(g[0], g[1]) for g in found])
            self.sig.done.emit(dict(km=km, minutes=minutes, line=line, points=[g[:3] for g in found],
                                    ungenau=[a for a, g in zip(self.addresses, found) if g[3]]))
        except OSError:
            self.sig.failed.emit("Keine Verbindung zum Kartendienst – km bitte von Hand eintragen.")
        except Exception as e:  # noqa: BLE001
            self.sig.failed.emit(str(e))


def calculate(addresses, on_done, on_failed):
    """Startet die Berechnung im Hintergrund. Rückgabe sofort; Ergebnis über die Callbacks (im GUI-Thread)."""
    job = _Job(addresses)
    job.sig.done.connect(on_done)
    job.sig.failed.connect(on_failed)
    job.setAutoDelete(True)
    calculate._keep = job.sig          # Signale am Leben halten, bis sie feuern
    QThreadPool.globalInstance().start(job)


HTML = """<!DOCTYPE html><html><head><meta charset="utf-8">
<style>%LEAFLETCSS%</style>
<style>
 html,body{margin:0;height:100%;background:transparent;font-family:'Segoe UI',system-ui,sans-serif;overflow:hidden}
 #map{position:absolute;inset:0;background:%BG%;border-radius:14px;overflow:hidden;
      box-shadow:inset 0 0 0 1px %LINE%}
 .leaflet-pane,.leaflet-control-container{border-radius:14px}
 .leaflet-control-attribution{font-size:9px;background:%ATTRBG%!important;color:%ATTR%}
 .leaflet-control-attribution a{color:%ATTR%}
 .leaflet-control-zoom a{background:%CARD%;color:%TEXT%;border-color:%LINE%!important}
 .leaflet-bar{border:none!important;box-shadow:0 2px 10px rgba(0,0,0,.18)!important;border-radius:10px!important;overflow:hidden}
 .pin{width:30px;height:30px;border-radius:50%;color:#fff;font:700 13px/30px 'Segoe UI',sans-serif;text-align:center;
      box-shadow:0 2px 8px rgba(0,0,0,.35);border:3px solid #fff}
 .tiles{filter:%FILTER%}
 .chip{position:absolute;z-index:999;left:12px;top:12px;background:%CARD%;color:%TEXT%;border-radius:12px;
       padding:9px 14px;box-shadow:0 4px 16px rgba(0,0,0,.18);font-size:13px;display:none}
 .chip b{font-size:17px;color:%ACC%}
 .empty{position:absolute;z-index:998;inset:0;display:flex;align-items:center;justify-content:center;pointer-events:none}
 .empty div{background:%CARD%;color:%MUTED%;padding:10px 16px;border-radius:12px;font-size:12.5px;
            box-shadow:0 4px 16px rgba(0,0,0,.12)}
</style></head><body>
<div id="map"></div><div class="chip" id="chip"></div>
<div class="empty" id="empty"><div>Adressen eingeben und „Route berechnen“ klicken</div></div>
<script>%LEAFLETJS%</script>
<script>
var map = L.map('map', {zoomControl:false, attributionControl:true}).setView([47.6, 13.8], 7);
L.control.zoom({position:'bottomright'}).addTo(map);
var osmAttr = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>';
// Kacheln holt Quittly selbst (mit Zwischenspeicher) – funktioniert auch hinter strengen Firewalls/Virenscannern
L.tileLayer('http://127.0.0.1:%PORT%/%STYLE%/{z}/{x}/{y}.png', {maxZoom: 19, attribution: osmAttr,
            className: 'tiles'}).addTo(map);
var layer = L.layerGroup().addTo(map);
function pin(c, t){ return L.divIcon({className:'', html:'<div class="pin" style="background:'+c+'">'+t+'</div>',
                                       iconSize:[30,30], iconAnchor:[15,15]}); }
function showRoute(d){
  layer.clearLayers();
  document.getElementById('empty').style.display='none';
  L.polyline(d.line, {color:'#ffffff', weight:9, opacity:.9}).addTo(layer);
  var pl = L.polyline(d.line, {color:'%ACC%', weight:5, opacity:1}).addTo(layer);
  d.points.forEach(function(p, i){
    var last = i == d.points.length-1;
    L.marker([p[0],p[1]], {icon: pin(i==0 ? '#16a34a' : (last ? '%ACC%' : '#6b7280'),
                                     i==0 ? 'A' : (last ? 'B' : i))}).addTo(layer).bindTooltip(p[2]);
  });
  map.fitBounds(pl.getBounds(), {padding:[40,40]});
  var c = document.getElementById('chip');
  c.innerHTML = '<b>' + d.km.toFixed(1).replace('.', ',') + ' km</b> &nbsp;·&nbsp; ca. ' + d.dauer;
  c.style.display='block';
}
function showPin(d){
  layer.clearLayers();
  document.getElementById('empty').style.display='none';
  L.marker([d.lat, d.lon], {icon: pin('%ACC%', '●')}).addTo(layer).bindTooltip(d.name);
  map.setView([d.lat, d.lon], 14);
  var c = document.getElementById('chip');
  if (d.info) { c.innerHTML = d.info; c.style.display='block'; } else { c.style.display='none'; }
}
function emptyText(t){ document.querySelector('#empty div').textContent = t; }
function clearRoute(){ layer.clearLayers(); document.getElementById('chip').style.display='none';
                       document.getElementById('empty').style.display='flex'; }
</script></body></html>"""


def register_scheme():
    """(Alt – nicht mehr nötig, bleibt für Kompatibilität.)"""
    return


def _cache_dir():
    from PySide6.QtCore import QStandardPaths
    d = Path(QStandardPaths.writableLocation(QStandardPaths.CacheLocation) or Path.home() / ".quittly-cache")
    d = d / "kartenkacheln"
    d.mkdir(parents=True, exist_ok=True)
    return d


# OpenStreetMap-Kacheln (frei nutzbar ohne Schlüssel). Das moderne, ruhige Aussehen kommt per Farbfilter in der Karte.
TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"


def _purge_old_cache():
    """Alte CARTO-Kacheln („API KEY REQUIRED“) aus Version 0.14 vom Vormittag entfernen."""
    import shutil
    for old in ("hell", "dunkel"):
        shutil.rmtree(_cache_dir() / old, ignore_errors=True)


def fetch_tile(style, z, x, y):
    """Kachel aus dem Zwischenspeicher oder von OpenStreetMap → PNG-Bytes oder None."""
    if not (0 <= z <= 19):
        return None
    f = _cache_dir() / "osm" / str(z) / str(x) / f"{y}.png"
    if f.exists() and f.stat().st_size > 100:
        return f.read_bytes()
    try:
        req = urllib.request.Request(TILE_URL.format(z=z, x=x, y=y), headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=10) as r:
            data = r.read()
    except Exception:  # noqa: BLE001
        return None
    if data[:4] != b"\x89PNG":
        return None
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(data)
    return data


_server = None
_seiten = {}


def seite(html):
    """HTML der Karte beim lokalen Webserver hinterlegen → Name der Seite. Die letzten Karten bleiben abrufbar."""
    import secrets
    name = secrets.token_hex(8)
    _seiten[name] = html
    while len(_seiten) > 12:
        _seiten.pop(next(iter(_seiten)))
    return name



def tile_server_port():
    """Kleiner lokaler Webserver (nur 127.0.0.1) liefert die Kartenkacheln an die Karte – Quittly holt sie selbst
    aus dem Internet und speichert sie zwischen. So klappt die Karte auch, wo der eingebaute Browser blockiert wird."""
    global _server
    if _server:
        return _server.server_address[1]
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            parts = self.path.split("?")[0].strip("/").split("/")
            if parts[0] == "karte":
                h = _seiten.get(parts[-1], "").encode("utf-8")
                self.send_response(200 if h else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(h)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(h)
                return
            try:
                style, z, x, y = parts[-4], int(parts[-3]), int(parts[-2]), int(parts[-1].split(".")[0])
                data = fetch_tile(style, z, x, y)
            except (IndexError, ValueError):
                data = None
            if not data:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png" if data[:4] == b"\x89PNG" else "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=604800")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    _server = ThreadingHTTPServer(("127.0.0.1", 0), H)
    _server.daemon_threads = True
    threading.Thread(target=_server.serve_forever, daemon=True).start()
    return _server.server_address[1]


def _dauer(minutes):
    m = int(round(minutes))
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


class RouteMap(QWidget):
    """Kartenansicht. Ohne Browser im System steht hier nur ein Hinweis, die km werden trotzdem berechnet."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.ready = False
        self._pending = None
        if not webansicht.vorhanden():
            self.view = None
            lab = QLabel("Kartenansicht nicht verfügbar – die km werden trotzdem berechnet.")
            lab.setObjectName("hint")
            lab.setWordWrap(True)
            lay.addWidget(lab)
            return
        flaeche = T.c("#ffffff")                                # hinter den runden Ecken der Karte
        self.view = webansicht.ansicht(self, hintergrund=flaeche)
        port = tile_server_port()
        try:
            _purge_old_cache()
        except Exception:  # noqa: BLE001
            pass
        dark = T.dark()
        acc = T.accent() or "#E74011"
        html = (HTML.replace("%STYLE%", "dunkel" if dark else "hell")
                .replace("%BG%", "#1f2023" if dark else "#eef0f3")
                .replace("%CARD%", "#26272b" if dark else "#ffffff")
                .replace("%TEXT%", "#f3f4f6" if dark else "#111827")
                .replace("%MUTED%", "#9ca3af" if dark else "#6b7280")
                .replace("%LINE%", "#3a3b40" if dark else "#e5e7eb")
                .replace("%ATTRBG%", "rgba(30,30,34,.7)" if dark else "rgba(255,255,255,.75)")
                .replace("%ATTR%", "#9ca3af" if dark else "#6b7280")
                .replace("%ACC%", acc)
                .replace("%FILTER%", "invert(1) hue-rotate(180deg) saturate(.35) brightness(.88) contrast(.92)" if dark
                         else "saturate(.55) brightness(1.04) contrast(.96)").replace("%PORT%", str(port)))
        html = (html.replace("%LEAFLETCSS%", (ASSETS / "leaflet.css").read_text(encoding="utf-8"))
                .replace("%LEAFLETJS%", (ASSETS / "leaflet.js").read_text(encoding="utf-8")))
        html = html.replace("background:transparent;font-family", f"background:{flaeche};font-family")
        self.view.loadFinished.connect(self._loaded)
        self.view.setUrl(QUrl(f"http://127.0.0.1:{port}/karte/{seite(html)}"))
        lay.addWidget(self.view)

    def _loaded(self, ok):
        self.ready = True
        if self._pending:
            self.show_route(self._pending)
        for js in getattr(self, "_queued", []):
            self.view.js(js)
        self._queued = []

    def _js(self, code):
        if not self.view:
            return
        if self.ready:
            self.view.js(code)
        else:
            self._queued = getattr(self, "_queued", []) + [code]

    def show_pin(self, lat, lon, name, info=""):
        self._js(f"showPin({json.dumps(dict(lat=lat, lon=lon, name=name, info=info))})")

    def set_empty_text(self, text):
        self._js(f"emptyText({json.dumps(text)})")

    def show_route(self, res):
        if not self.view:
            return
        if not self.ready:
            self._pending = res
            return
        d = dict(km=res["km"], dauer=_dauer(res["minutes"]), line=res["line"],
                 points=[[p[0], p[1], p[2]] for p in res["points"]])
        self.view.js(f"showRoute({json.dumps(d)})")

    def clear(self):
        if self.view and self.ready:
            self.view.js("clearRoute()")
