"""Nach dem Bauen: Teile entfernen, die Quittly nicht braucht (Entwicklerdateien, fremde Sprachen, 3D- und QML-Bausteine).
Aufruf: python verschlanken.py dist/Quittly  (Windows)  oder  python verschlanken.py dist/Quittly.app  (Mac)

Karte und Webmail benutzen seit 1.0.9 den Browser des Systems. Der mitgelieferte (Qt6WebEngine) und alles, was nur er
brauchte (Qml, Quick, Positioning), kommt deshalb weg. BLEIBT wird nie angefasst."""
import re
import shutil
import sys
from pathlib import Path

BLEIBT = re.compile(r"(Qt6?|^)(OpenGL\w*|"
                    r"Network|PrintSupport|Core|Gui|Widgets|Svg|SvgWidgets|Pdf|PdfWidgets|Multimedia|MultimediaWidgets|DBus)(\.|$)")
WEG = re.compile(r"^(lib)?Qt6?(WebEngine|WebChannel|WebView|WebSockets|Qml|Quick|Positioning|MultimediaQuick|"
                 r"3D|Labs|Graphs|Charts|DataVisualization|Designer|VirtualKeyboard|Sensors|Scxml|StateMachine|RemoteObjects|TextToSpeech|"
                 r"Location|ShaderTools|Test)")
SPRACHEN = ("de", "en")


def groesse(p):
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file() and not f.is_symlink()) if p.is_dir() else p.stat().st_size


def ballast(wurzel):
    """Alles, was weg kann."""
    out = []
    for p in sorted(wurzel.rglob("*")):
        if any(o in p.parents for o in out[-1:]):
            continue
        n, teile = p.name, p.parts
        if p.is_symlink() and not p.exists():
            out.append(p)
        elif re.search(r"\.debug\.(pak|bin)$", n) or n.lower().startswith(("qtwebengine", "libqtwebengine")) or (n.startswith("webview2") and p.suffix == ".h") or (p.is_dir() and n == "cppwinrt"):
            out.append(p)
        elif p.is_dir() and n == "qmltooling" or n.startswith(("qtvirtualkeyboardplugin", "libqtvirtualkeyboardplugin")):
            out.append(p)
        elif n == "qml" and p.is_dir() and ("PySide6" in teile or "Resources" in teile):
            out.append(p)
        elif n.startswith("_avif") and "PIL" in teile:
            out.append(p)
        elif "translations" in teile and p.is_file() and n.endswith((".qm", ".pak")):
            sprache = re.split(r"[_.]", n.removesuffix(".qm").removesuffix(".pak"), maxsplit=1)
            sprache = sprache[-1] if n.endswith(".qm") else n.removesuffix(".pak")
            if not sprache.startswith(SPRACHEN):
                out.append(p)
        elif WEG.match(n) and not BLEIBT.match(n) and ("PySide6" in teile or "Frameworks" in teile or p.is_symlink()):
            out.append(p)
    return out


def main():
    wurzel = Path(sys.argv[1])
    if not wurzel.is_dir():
        sys.exit(f"Ordner fehlt: {wurzel}")
    vorher, weg = groesse(wurzel), ballast(wurzel)
    if "--nur-zeigen" in sys.argv:
        for p in weg:
            print(p.relative_to(wurzel))
        return
    for p in weg:
        if p.is_dir() and not p.is_symlink():
            shutil.rmtree(p)
        elif p.is_symlink() or p.exists():
            p.unlink()
    for p in sorted(wurzel.rglob("*"), reverse=True):          # verwaiste Verknüpfungen (Mac)
        if p.is_symlink() and not p.exists():
            p.unlink()
    print(f"Verschlankt: {vorher / 1e6:.0f} MB -> {groesse(wurzel) / 1e6:.0f} MB, {len(weg)} Teile entfernt")


if __name__ == "__main__":
    main()
