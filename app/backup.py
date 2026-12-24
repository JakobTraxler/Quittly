"""Sicherung – eine ZIP-Datei mit ALLEM (Datenbank, Belege, Rechnungen, Dokumente, Logo …).

* Wann:  beim Schließen von Quittly bzw. Herunterfahren von Windows (wenn sich etwas geändert hat)
         und beim Start, falls heute noch keine Sicherung gemacht wurde. Dazu „Jetzt sichern“.
         Ein leerer Datenbestand wird nie automatisch gesichert.
* Name:  Quittly_<Datum>.zip – pro Tag eine Datei, mehrmals am Tag wird sie überschrieben.
* Aufbewahrung:
    - im Backup-Ordner die letzten 3 Sicherungen
    - in Unterordnern pro Jahr (z. B. 2026\\) die letzte Sicherung jedes Monats, 12 Monate lang
* Eine solche ZIP reicht, um auf einem neuen PC alles wiederherzustellen.
* Ältere Quittly-Versionen haben in „datenbank\\“ + „dateien\\“ gesichert – diese Stände
  werden weiterhin angezeigt und können wiederhergestellt werden.
"""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

PREFIX = "Quittly_"
KEEP_DAILY = 3
KEEP_MONTHS = 12
DATE_FMT = "%Y-%m-%d"
FILES = "dateien/"                    # Ordner in der ZIP für alle Dateien des Datenordners
# alte Sicherungsart (bis Version 0.5)
OLD_ROOT = "_hauptordner"
OLD_STAMP = "%Y-%m-%d_%H-%M-%S"
_NAME_RE = re.compile(r"^Quittly_(\d{4}-\d{2}-\d{2})\.zip$")


class BackupManager:
    def __init__(self, db, backup_dir):
        self.db = db
        self.set_dir(backup_dir)

    def set_dir(self, backup_dir):
        self.dir = Path(backup_dir)
        self.state_path = self.dir / "status.json"
        self.old_db_dir = self.dir / "datenbank"
        self.old_files_dir = self.dir / "dateien"

    # ------------------------------------------------------------ Status
    def _state(self):
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_state(self, st):
        self.state_path.write_text(json.dumps(st, indent=2), encoding="utf-8")

    def last_backup_time(self):
        return self._state().get("last_time")

    def is_due(self):
        """True, wenn heute noch keine Sicherung gemacht wurde (holt z. B. eine beim Herunterfahren
        verpasste Sicherung beim nächsten Start nach)."""
        t = self.last_backup_time()
        if not t or not self.list_backups():
            return True
        try:
            return datetime.fromisoformat(t).date() < date.today()
        except ValueError:
            return True

    def has_data(self):
        return self.db.one(
            "SELECT (SELECT COUNT(*) FROM bookings) + (SELECT COUNT(*) FROM documents) n")["n"] > 0

    # ------------------------------------------------------------ Dateien des Datenordners
    def _data_files(self):
        """Alle Dateien im Datenordner außer der Datenbank selbst und einem evtl. darin liegenden Backup-Ordner."""
        data = self.db.data_dir.resolve()
        try:
            bdir = self.dir.resolve()
        except OSError:
            bdir = None
        for root, dirs, files in os.walk(data):
            r = Path(root)
            if bdir is not None:
                dirs[:] = [d for d in dirs if (r / d).resolve() != bdir]
            for f in files:
                p = r / f
                if r == data and f.startswith("daten.db"):
                    continue
                yield p, p.relative_to(data).as_posix()

    def _fingerprint(self, db_bytes, files):
        h = hashlib.sha256(db_bytes)
        for p, rel in sorted(files, key=lambda x: x[1]):
            st = p.stat()
            h.update(f"{rel}|{st.st_size}|{int(st.st_mtime)}\n".encode("utf-8"))
        return h.hexdigest()

    # ------------------------------------------------------------ Sichern
    def run(self, force=False):
        """Erstellt die Sicherung des heutigen Tages (überschreibt eine vom selben Tag).
        Ohne force nur, wenn sich seit der letzten Sicherung etwas geändert hat.
        Gibt (gemacht: bool, text) zurück."""
        if not force and not self.has_data():
            # leerer Datenbestand (z. B. falscher/neuer Datenordner) – darf keine guten Sicherungen verdrängen
            return False, "Keine Daten vorhanden – nicht gesichert"
        self.dir.mkdir(parents=True, exist_ok=True)
        st = self._state()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_db = Path(tmp) / "daten.db"
            dst = sqlite3.connect(tmp_db)
            self.db.con.backup(dst)               # konsistente Kopie auch während der Nutzung
            dst.close()
            db_bytes = tmp_db.read_bytes()
            files = list(self._data_files())
            digest = self._fingerprint(db_bytes, files)
            if not force and digest == st.get("last_hash") and self.list_backups():
                return False, "Keine Änderungen seit der letzten Sicherung"
            now = datetime.now()
            target = self.dir / f"{PREFIX}{now.strftime(DATE_FMT)}.zip"
            part = target.with_suffix(".zip.teil")   # erst fertig schreiben, dann umbenennen
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
                z.writestr("daten.db", db_bytes)
                for p, rel in files:
                    z.write(p, FILES + rel)
                z.writestr("info.json", json.dumps({
                    "programm": "Quittly", "format": 2, "zeit": now.isoformat(timespec="seconds"),
                    "dateien": len(files)}, indent=2))
            os.replace(part, target)
        self._monthly_copy(target, now.date())
        st.update(last_hash=digest, last_time=now.isoformat(timespec="seconds"))
        self._save_state(st)
        self._prune()
        mb = target.stat().st_size / 1024 / 1024
        return True, f"Gesichert: {target.name} ({len(files)} Dateien, {mb:.1f} MB)"

    def _monthly_copy(self, src, day):
        """Hält im Jahresordner genau eine Sicherung pro Monat – immer die neueste."""
        ydir = self.dir / str(day.year)
        ydir.mkdir(exist_ok=True)
        tgt = ydir / src.name
        same_month = list(ydir.glob(f"{PREFIX}{day.year}-{day.month:02d}-*.zip"))
        if any(f.name > tgt.name for f in same_month):   # es gibt schon einen neueren Monatsstand
            return
        shutil.copy2(src, tgt)
        for f in same_month:
            if f != tgt:
                try:
                    f.unlink()
                except OSError:
                    pass

    # ------------------------------------------------------------ Aufräumen
    def _dated(self, folder):
        out = []
        if folder.exists():
            for f in folder.glob(f"{PREFIX}*.zip"):
                m = _NAME_RE.match(f.name)
                if m:
                    try:
                        out.append((datetime.strptime(m.group(1), DATE_FMT), f))
                    except ValueError:
                        pass
        return sorted(out, reverse=True)

    def _prune(self, today=None):
        today = today or date.today()
        for _, f in self._dated(self.dir)[KEEP_DAILY:]:
            try:
                f.unlink()
            except OSError:
                pass
        limit = (today.year * 12 + today.month - 1) - (KEEP_MONTHS - 1)   # aktueller + 11 frühere Monate
        for ydir in self.dir.iterdir() if self.dir.exists() else []:
            if not (ydir.is_dir() and ydir.name.isdigit()):
                continue
            for t, f in self._dated(ydir):
                if t.year * 12 + t.month - 1 < limit:
                    try:
                        f.unlink()
                    except OSError:
                        pass
            try:
                ydir.rmdir()           # nur wenn leer
            except OSError:
                pass

    # ------------------------------------------------------------ Auflisten
    def list_backups(self):
        """[(zeit, pfad, art)] – neueste zuerst. art: 'Tag', 'Monat' oder 'alt'."""
        out, seen = [], set()
        for t, f in self._dated(self.dir):
            out.append((t, f, "Tag"))
            seen.add(f.name)
        if self.dir.exists():
            for ydir in self.dir.iterdir():
                if ydir.is_dir() and ydir.name.isdigit():
                    for t, f in self._dated(ydir):
                        if f.name not in seen:
                            out.append((t, f, "Monat"))
        if self.old_db_dir.exists():
            for f in self.old_db_dir.glob("backup_*.zip"):
                try:
                    out.append((datetime.strptime(f.stem[len("backup_"):], OLD_STAMP), f, "alt"))
                except ValueError:
                    pass
        return sorted(out, key=lambda x: x[0], reverse=True)

    @staticmethod
    def is_backup_zip(path):
        try:
            with zipfile.ZipFile(path) as z:
                return "daten.db" in z.namelist()
        except (OSError, zipfile.BadZipFile):
            return False

    # ------------------------------------------------------------ Wiederherstellen
    def restore(self, zip_path):
        """Stellt Datenbank und Dateien aus einer Sicherung wieder her.
        Vorher wird der aktuelle Stand gesichert (falls schon Daten vorhanden sind).
        Gibt die Anzahl wiederhergestellter Dateien zurück."""
        zip_path = Path(zip_path)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            local = tmp / "sicherung.zip"           # Kopie – die Sicherung selbst wird nie verändert
            shutil.copy2(zip_path, local)
            with zipfile.ZipFile(local) as z:
                names = z.namelist()
                if "daten.db" not in names:
                    raise ValueError("Diese ZIP-Datei ist keine Quittly-Sicherung (daten.db fehlt).")
                kaputt = "Diese Sicherung ist beschädigt ({}) und wurde nicht eingespielt. Deine aktuellen Daten " \
                         "sind unverändert. Bitte eine andere Sicherung wählen."
                try:
                    bad = z.testzip()
                except Exception as e:  # noqa: BLE001 – z. B. fehlerhafte Komprimierung
                    raise ValueError(kaputt.format("Datei lässt sich nicht entpacken")) from e
                if bad:
                    raise ValueError(kaputt.format(f"Fehler in „{bad}“"))
                check = tmp / "pruefung.db"
                check.write_bytes(z.read("daten.db"))
                con = None
                try:
                    con = sqlite3.connect(check)
                    ok = con.execute("PRAGMA quick_check").fetchone()[0] == "ok" and \
                        con.execute("SELECT 1 FROM sqlite_master WHERE name='bookings'").fetchone()
                except sqlite3.DatabaseError:
                    ok = False
                finally:
                    if con is not None:
                        con.close()
                if not ok:
                    raise ValueError(kaputt.format("Datenbank nicht lesbar"))
            if self.has_data():
                self._safety_backup()
            data_dir = self.db.data_dir
            self.db.close()
            restored = 0
            try:
                with zipfile.ZipFile(local) as z:
                    (data_dir / "daten.db").write_bytes(z.read("daten.db"))
                    for n in names:
                        if not n.startswith(FILES) or n.endswith("/"):
                            continue
                        rel = Path(*n[len(FILES):].split("/"))
                        if ".." in rel.parts or rel.is_absolute():
                            continue
                        t = data_dir / rel
                        t.parent.mkdir(parents=True, exist_ok=True)
                        with z.open(n) as src, open(t, "wb") as dst:
                            shutil.copyfileobj(src, dst)
                        restored += 1
                if not any(n.startswith(FILES) for n in names):
                    restored += self._restore_old_files(data_dir)   # alte Sicherungsart
            finally:
                self.db.open()
        return restored

    def _safety_backup(self):
        """Aktuellen Stand vor dem Wiederherstellen extra ablegen (überschreibt keine Tages-Sicherung)."""
        sdir = self.dir / "vor-wiederherstellung"
        sdir.mkdir(parents=True, exist_ok=True)
        tgt = sdir / f"Stand_{datetime.now():%Y-%m-%d_%H-%M-%S}.zip"
        files = list(self._data_files())
        with tempfile.TemporaryDirectory() as tmp:
            tmp_db = Path(tmp) / "daten.db"
            dst = sqlite3.connect(tmp_db)
            self.db.con.backup(dst)
            dst.close()
            with zipfile.ZipFile(tgt, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
                z.write(tmp_db, "daten.db")
                for p, rel in files:
                    z.write(p, FILES + rel)
        for f in sorted(sdir.glob("Stand_*.zip"), reverse=True)[3:]:
            try:
                f.unlink()
            except OSError:
                pass

    # ------------------------------------------------------------ Stand vor einem Import („Letzten Import rückgängig“)
    def _db_kopie(self, ziel):
        dst = sqlite3.connect(ziel)
        self.db.con.backup(dst)
        dst.close()

    def vor_import(self):
        """Nur die Datenbank merken (Belegdateien bleiben ohnehin liegen). Gibt den Pfad zurück."""
        d = self.dir / "vor-import"
        d.mkdir(parents=True, exist_ok=True)
        t = datetime.now()
        while (ziel := d / f"Stand_{t:%Y-%m-%d_%H-%M-%S}.db").exists():
            t += timedelta(seconds=1)
        self._db_kopie(ziel)
        for f in sorted(d.glob("Stand_*.db"), reverse=True)[5:]:
            self.verwerfen(f)
        return ziel

    @staticmethod
    def verwerfen(stand):
        for f in (Path(stand), Path(stand).with_suffix(".json")):
            try:
                f.unlink(missing_ok=True)
            except OSError:
                pass

    def zaehler(self):
        """Fingerabdruck der eigentlichen Daten – zeigt, ob sich etwas geändert hat."""
        h = hashlib.sha256()
        for t in ("bookings", "documents", "document_items", "payments", "contacts", "attachments", "equipment", "jobs", "trips",
                  "products", "rules"):
            try:
                for r in self.db.con.execute(f"SELECT * FROM {t} ORDER BY id"):
                    h.update(repr(tuple(r)).encode("utf-8", "replace"))
            except sqlite3.OperationalError:
                continue
        return h.hexdigest()

    def import_fertig(self, stand):
        Path(stand).with_suffix(".json").write_text(json.dumps({"danach": self.zaehler()}), encoding="utf-8")

    def import_staende(self):
        out = []
        for f in (self.dir / "vor-import").glob("Stand_*.db"):
            try:
                if f.with_suffix(".json").exists():
                    out.append((datetime.strptime(f.stem[6:], OLD_STAMP), f))
            except ValueError:
                pass
        return sorted(out, reverse=True)

    def seither_geaendert(self, stand):
        try:
            return json.loads(Path(stand).with_suffix(".json").read_text(encoding="utf-8"))["danach"] != self.zaehler()
        except (OSError, ValueError, KeyError):
            return True

    def import_zurueck(self, stand):
        """Datenbank auf den Stand vor dem Import zurücksetzen; der jetzige Stand wird vorher gesichert."""
        con = sqlite3.connect(stand)
        try:
            ok = con.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        except sqlite3.DatabaseError:
            ok = False
        finally:
            con.close()
        if not ok:
            raise ValueError("Der gemerkte Stand ist beschädigt. Deine Daten sind unverändert.")
        self._safety_backup()
        ziel = self.db.data_dir / "daten.db"
        self.db.close()
        try:
            for x in ("-wal", "-shm"):
                Path(str(ziel) + x).unlink(missing_ok=True)
            shutil.copy2(stand, ziel)
        finally:
            self.db.open()
        self.verwerfen(stand)

    def _restore_old_files(self, data_dir):
        n = 0
        if self.old_files_dir.exists():
            for f in self.old_files_dir.rglob("*"):
                if f.is_file():
                    rel = f.relative_to(self.old_files_dir)
                    t = data_dir / (Path(*rel.parts[1:]) if rel.parts[0] == OLD_ROOT else rel)
                    if not t.exists():
                        t.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(f, t)
                        n += 1
        return n
