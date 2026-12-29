"""Nach dem Bauen: Teile entfernen, die Quittly nicht braucht (Entwicklerdateien, fremde Sprachen, 3D- und QML-Bausteine).
Aufruf: python verschlanken.py dist/Quittly  (Windows)  oder  python verschlanken.py dist/Quittly.app  (Mac)

Für die Karte und das Webmail braucht Qt weiterhin: Qt6WebEngineCore, Qt6WebChannel, Qt6Qml*, Qt6Quick, Qt6QuickWidgets,
Qt6OpenGL, Qt6Positioning, Qt6Network, Qt6PrintSupport. Die stehen in BLEIBT und werden nie angefasst."""
import re
import shutil
import sys
from pathlib import Path

BLEIBT = re.compile(r"(Qt6?|^)(WebEngine\w*|WebChannel\w*|Qml|QmlModels|QmlMeta|QmlWorkerScript|Quick|QuickWidgets|OpenGL\w*|Positioning|"
                    r"Network|PrintSupport|Core|Gui|Widgets|Svg|SvgWidgets|Pdf|PdfWidgets|Multimedia|MultimediaWidgets|DBus)(\.|$)")
WEG = re.compile(r"^(lib)?Qt6?(Quick(3D|Controls|Dialogs|Templates|Timeline|Shapes|Particles|Effects|Layouts|VectorImage|Test|Studio|Designer|NativeStyle)|"
                 r"3D|Labs|Graphs|Charts|DataVisualization|Designer|VirtualKeyboard|Sensors|Scxml|StateMachine|RemoteObjects|TextToSpeech|"
                 r"Location|ShaderTools|Test|QmlCompiler|QmlLocalStorage|QmlXmlListModel|QmlNetwork)")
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
        elif re.search(r"\.debug\.(pak|bin)$", n) or n == "qtwebengine_devtools_resources.pak":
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
