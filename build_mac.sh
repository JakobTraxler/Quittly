#!/bin/bash
# =====================================================================
#  Quittly als Mac-App bauen (Apple Silicon M1–M4 und Intel)
#  Auf dem Mac im Terminal:   bash build_mac.sh
#  Ergebnis:  dist/Quittly.app  und  dist/Quittly-Mac.dmg  (zum Weitergeben)
#  Voraussetzung: Python 3.12 oder 3.13 von https://www.python.org/downloads/macos/
# =====================================================================
set -e
cd "$(dirname "$0")"

echo "== Quittly für macOS bauen =="
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 fehlt. Bitte von https://www.python.org/downloads/macos/ installieren und erneut starten."
  open "https://www.python.org/downloads/macos/" || true
  exit 1
fi
PYV=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
echo "Python $PYV · $(uname -m)"

# Eigene Umgebung (die Windows-.venv aus dem Ordner wird nicht verwendet)
python3 -m venv .venv-mac
source .venv-mac/bin/activate
pip install -q --upgrade pip
# cryptography nur als fertiges Paket: Für Intel-Macs gibt es die neueste Version nicht fertig, selbst übersetzen dauert ewig
pip install -q --only-binary=cryptography,cffi "PySide6-Essentials>=6.12" "PySide6-Addons>=6.12" "PySide6-Pdf>=6.12" "pyobjc-framework-WebKit>=11" "openpyxl>=3.1" "pypdf>=4.0" "segno>=1.5" "spylls>=0.1.7" "cryptography>=42" "pdfminer.six>=20240706" pyinstaller

# App-Icon (.icns) aus icon.png erzeugen – nach Apple-Vorgabe (Rand + runde Ecken), sonst wirkt es im Dock zu groß
rm -rf build/icon.iconset && mkdir -p build/icon.iconset
QT_QPA_PLATFORM=offscreen python3 -c "
from PySide6.QtGui import QGuiApplication; app = QGuiApplication([])
from app.imaging import mac_dock_image
mac_dock_image('app/assets/icon.png').save('build/icon_mac.png')
" || cp app/assets/icon.png build/icon_mac.png
for s in 16 32 128 256 512; do
  sips -z $s $s build/icon_mac.png --out build/icon.iconset/icon_${s}x${s}.png >/dev/null
  sips -z $((s*2)) $((s*2)) build/icon_mac.png --out build/icon.iconset/icon_${s}x${s}@2x.png >/dev/null
done
iconutil -c icns build/icon.iconset -o build/Quittly.icns

# Bauen – NUR Schriften und Standard-Icon kommen mit, keine privaten Daten (app/assets/private bleibt draußen)
rm -rf dist build/Quittly
VERSION=$(python3 -c 'import re; print(re.search(r"VERSION = \"(.+?)\"", open("app/core.py", encoding="utf-8").read()).group(1))')
pyinstaller --noconfirm --windowed --name Quittly --collect-data pdfminer \
  --icon build/Quittly.icns \
  --osx-bundle-identifier at.quittly.app \
  --add-data "app/assets/fonts:app/assets/fonts" \
  --add-data "app/assets/leaflet:app/assets/leaflet" \
  --add-data "app/assets/anleitung:app/assets/anleitung" \
  --add-data "app/assets/woerterbuch:app/assets/woerterbuch" \
  --add-data "app/assets/qtbase_de.qm:app/assets" \
  --add-data "app/assets/icon.png:app/assets" \
  --add-data "app/assets/zeichen.png:app/assets" \
  --add-data "LICENSE:." \
  --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets \
  main.py

# Version + deutsche Sprache in die App eintragen
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $VERSION" dist/Quittly.app/Contents/Info.plist 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :CFBundleDevelopmentRegion string de" dist/Quittly.app/Contents/Info.plist 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :NSHighResolutionCapable bool true" dist/Quittly.app/Contents/Info.plist 2>/dev/null || true

# Karte: Kartenbilder kommen vom eigenen kleinen Webserver (127.0.0.1, ohne https), das Webmail darf jede Adresse öffnen
/usr/libexec/PlistBuddy -c "Add :NSAppTransportSecurity dict" -c "Add :NSAppTransportSecurity:NSAllowsLocalNetworking bool true" \
  -c "Add :NSAppTransportSecurity:NSAllowsArbitraryLoadsInWebContent bool true" dist/Quittly.app/Contents/Info.plist

# Teile entfernen, die Quittly nicht braucht (vor dem Signieren!)
python3 verschlanken.py dist/Quittly.app

# Ad-hoc signieren (sonst meldet macOS auf Apple-Silicon-Macs „App ist beschädigt“)
codesign --force --deep --sign - dist/Quittly.app

# Beim automatischen Bau: Läuft die verschlankte App noch? Sonst abbrechen.
if [ -n "$CI" ]; then
  dist/Quittly.app/Contents/MacOS/Quittly --bautest "$PWD/bautest.txt" || { cat bautest.txt; exit 1; }
  cat bautest.txt
fi

# DMG zum Weitergeben (mit Verknüpfung zum Programme-Ordner)
rm -rf build/dmg && mkdir -p build/dmg
cp -R dist/Quittly.app build/dmg/
ln -s /Applications build/dmg/Programme
for versuch in 1 2 3 4 5; do      # „Resource busy“ kommt manchmal vor und ist kurz danach vorbei
  hdiutil create -volname "Quittly $VERSION" -srcfolder build/dmg -ov -format UDZO dist/Quittly-Mac.dmg >/dev/null && break
  [ "$versuch" = 5 ] && exit 1
  sleep 10
done

echo
echo "FERTIG!"
echo "  App:              dist/Quittly.app"
echo "  Zum Weitergeben:  dist/Quittly-Mac.dmg   ($(uname -m))"
[ -z "$CI" ] && open dist || true
