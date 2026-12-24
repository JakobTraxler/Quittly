"""Testversion: arbeitet auf einer Kopie der Daten in einem eigenen Ordner. Die echten Daten werden nur gelesen."""
import json
import os
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

AN = bool(os.environ.get("QUITTLY_TEST"))


def ordner():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Quittly-Test"


def echte_daten():
    """Datenordner der normalen Installation (aus deren Einstellungen) oder None."""
    if os.environ.get("APPDATA"):
        base = Path(os.environ["APPDATA"])
    else:
        import sys
        base = Path.home() / ("Library/Application Support" if sys.platform == "darwin" else ".config")
    try:
        d = Path(json.loads((base / "Quittly" / "config.json").read_text(encoding="utf-8"))["data_dir"])
        return d if (d / "daten.db").exists() else None
    except (OSError, ValueError, KeyError):
        return None


def kopieren(quelle, ziel):
    """Konsistente Kopie, auch wenn Quittly gerade offen ist. Die Quelle wird nur gelesen."""
    neu = ziel.with_name(ziel.name + "_neu")
    shutil.rmtree(neu, ignore_errors=True)
    shutil.copytree(quelle, neu, ignore=shutil.ignore_patterns("daten.db*", "Backup*"))
    q = sqlite3.connect(f"{(quelle / 'daten.db').resolve().as_uri()}?mode=ro", uri=True)
    z = sqlite3.connect(neu / "daten.db")
    try:
        q.backup(z)
    finally:
        z.close()
        q.close()
    shutil.rmtree(ziel, ignore_errors=True)
    neu.rename(ziel)


def vorbereiten(config):
    """Vor dem Start der Testversion: Kopie anlegen oder die vorhandene weiterverwenden."""
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import Qt
    ziel, quelle = ordner() / "Daten", echte_daten()
    config.data.update(data_dir=str(ziel), backup_dir=str(ordner() / "Sicherung"), handy_ordner="")
    config.save()
    da = (ziel / "daten.db").exists()
    if not quelle:
        return
    box = QMessageBox(QMessageBox.Information, "Quittly Testversion", "Das ist die Testversion. Sie arbeitet auf einer Kopie deiner Daten.")
    t = "Deine echten Daten werden nur gelesen. Was du hier eingibst, landet nur in der Kopie."
    if da:
        t += f"\n\nDie vorhandene Testkopie ist vom {datetime.fromtimestamp((ordner() / 'stand.txt').stat().st_mtime):%d.%m.%Y, %H:%M}." \
            if (ordner() / "stand.txt").exists() else ""
        weiter = box.addButton("Weiter mit der Testkopie", QMessageBox.AcceptRole)
        neu = box.addButton("Neue Kopie holen", QMessageBox.ActionRole)
    else:
        weiter, neu = None, box.addButton("Kopie anlegen und starten", QMessageBox.AcceptRole)
    leer = box.addButton("Leer beginnen", QMessageBox.ActionRole)
    box.setInformativeText(t)
    box.exec()
    k = box.clickedButton()
    if k is neu or (k is not leer and not da):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            kopieren(quelle, ziel)
            (ordner() / "stand.txt").write_text(str(quelle), encoding="utf-8")
        except (OSError, sqlite3.Error) as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(None, "Kopie nicht angelegt", f"{e}\n\nDie Testversion startet mit leeren Daten.")
            shutil.rmtree(ziel, ignore_errors=True)
            return
        QApplication.restoreOverrideCursor()
    elif k is leer:
        shutil.rmtree(ziel, ignore_errors=True)
