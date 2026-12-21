"""Tastenkürzel: Liste aller Kürzel (änderbar unter Einstellungen → Tastenkürzel), gespeichert pro PC."""
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QLineEdit, QPushButton

# (Schlüssel, Standard, Name, Beschreibung, Gruppe)
HOTKEYS = [
    ("neu", "Ctrl+N", "Neu anlegen",
     "Im aktuellen Bereich etwas Neues anlegen: Ausgabe (Buchungen), Rechnung, Auftrag, Kontakt, Fahrt, Produkt, "
     "Equipment.", "Allgemein"),
    ("neu2", "Ctrl+Shift+N", "Neu anlegen (Variante)",
     "Die zweite Variante: Einnahme (Buchungen), Angebot (Rechnungen), Lieferant (Kontakte).", "Allgemein"),
    ("suchen", "Ctrl+F", "Suchen im Bereich", "Springt in das Suchfeld des aktuellen Bereichs.", "Allgemein"),
    ("global", "Ctrl+K", "Überall suchen",
     "Sucht gleichzeitig in Kunden, Aufträgen, Rechnungen und Buchungen – Enter öffnet den Treffer.", "Allgemein"),
    ("loeschen", "Del", "Löschen", "Löscht die markierten Einträge (immer mit Rückfrage).", "Allgemein"),
    ("aktualisieren", "F5", "Aktualisieren", "Lädt die Listen neu (z. B. nach Änderungen in Ordnern).",
     "Allgemein"),
    ("importieren", "Ctrl+I", "Importieren …", "Öffnet den Import (Kontoauszug, Belege, sevdesk …).", "Allgemein"),
    ("mail", "Ctrl+M", "Mail-Seitenleiste ein/aus", "Dein Webmail rechts neben Quittly.", "Allgemein"),
    ("privat", "Ctrl+Shift+P", "Privatmodus 👓 ein/aus", "Wie ein Klick auf das Logo.", "Allgemein"),
    ("sichern", "Ctrl+S", "Sicherung erstellen",
     "Im Hauptfenster: Sicherungs-ZIP mit allen Daten und Belegen erstellen.", "Allgemein"),
    ("dialog_speichern", "Ctrl+S", "Fenster speichern",
     "In einem geöffneten Fenster (Rechnung, Auftrag, Buchung …): Speichern und schließen.", "Fenster"),
    ("zoom_in", "Ctrl++", "Vorschau vergrößern", "In jeder Vorschau (PDF, Bild, Tabelle …). Auch Strg + Mausrad.",
     "Vorschau"),
    ("zoom_out", "Ctrl+-", "Vorschau verkleinern", "In jeder Vorschau.", "Vorschau"),
    ("zoom_fit", "Ctrl+0", "Vorschau einpassen", "Zurück auf „an Fenster anpassen“.", "Vorschau"),
    ("g_uebersicht", "Ctrl+1", "Gehe zu: Übersicht", "", "Bereiche"),
    ("g_auftraege", "Ctrl+2", "Gehe zu: Aufträge", "", "Bereiche"),
    ("g_rechnung", "Ctrl+3", "Gehe zu: Angebote & Rechnungen", "", "Bereiche"),
    ("g_kontakte", "Ctrl+4", "Gehe zu: Kontakte", "", "Bereiche"),
    ("g_produkte", "Ctrl+5", "Gehe zu: Kalkulation & Produkte", "", "Bereiche"),
    ("g_buchungen", "Ctrl+6", "Gehe zu: Buchungen", "", "Bereiche"),
    ("g_fahrten", "Ctrl+7", "Gehe zu: Fahrtenbuch", "", "Bereiche"),
    ("g_equipment", "Ctrl+8", "Gehe zu: Equipment", "", "Bereiche"),
    ("g_dokumente", "Ctrl+9", "Gehe zu: Dokumente", "", "Bereiche"),
    ("g_einstellungen", "Ctrl+,", "Gehe zu: Einstellungen", "", "Bereiche"),
]


def _st():
    return QSettings("Quittly", "Quittly")


def get(key):
    default = next((h[1] for h in HOTKEYS if h[0] == key), "")
    v = _st().value(f"hotkeys/{key}")
    return default if v is None else str(v)


def set_all(values):
    st = _st()
    for key, seq in values.items():
        st.setValue(f"hotkeys/{key}", seq)


def reset_all():
    _st().remove("hotkeys")


def native(seq):
    """Anzeige in der Systemschreibweise (Strg+N bzw. ⌘N am Mac)."""
    if not seq:
        return "—"
    t = QKeySequence(seq).toString(QKeySequence.NativeText)
    import sys
    if sys.platform != "darwin":
        for en, de in (("Ctrl", "Strg"), ("Shift", "Umschalt"), ("Del", "Entf"), ("Return", "Enter")):
            t = t.replace(en, de)
    return t


class HotkeyManager:
    """Legt die Kürzel im Hauptfenster an und erneuert sie nach Änderungen."""

    def __init__(self, main):
        self.main = main
        self.shortcuts = []

    def apply(self):
        for sc in self.shortcuts:
            sc.setEnabled(False)
            sc.setParent(None)
            sc.deleteLater()
        self.shortcuts = []
        m = self.main
        acts = {
            "neu": lambda: self._tab_call("new", 1),
            "neu2": lambda: self._tab_call("new", 2),
            "suchen": self._focus_search,
            "global": m.global_search,
            "loeschen": lambda: self._tab_call("delete", 0, need_table_focus=True),
            "aktualisieren": m.changed,
            "importieren": m.import_any,
            "sichern": m.save_now,
            "mail": m.toggle_mail,
            "privat": m.toggle_private,
        }
        for key, *_ in HOTKEYS:
            if key.startswith("g_"):
                acts[key] = (lambda k=key[2:]: m.go(k))
        for key, *_ in HOTKEYS:
            seq = get(key)
            if not seq or key not in acts:
                continue
            sc = QShortcut(QKeySequence(seq), m)
            sc.setContext(Qt.WindowShortcut)
            sc.activated.connect(acts[key])
            self.shortcuts.append(sc)

    def _current_tab(self):
        return self.main.tabs.currentWidget()

    def _tab_call(self, name, variant, need_table_focus=False):
        tab = self._current_tab()
        fn = getattr(tab, name, None)
        if not fn:
            return
        if need_table_focus:
            from PySide6.QtWidgets import QAbstractItemView, QApplication
            fw = QApplication.focusWidget()
            while fw is not None and not isinstance(fw, QAbstractItemView):
                fw = fw.parentWidget()
            if fw is None or not tab.isAncestorOf(fw):
                return
        if name != "new":
            return fn()
        cls = type(tab).__name__
        args = {("BuchungenTab", 1): ("A",), ("BuchungenTab", 2): ("E",),
                ("DocumentsTab", 1): ("Rechnung",), ("DocumentsTab", 2): ("Angebot",),
                ("ContactsTab", 1): ("Kunde",), ("ContactsTab", 2): ("Lieferant",)}.get((cls, variant))
        if args is None and variant == 2:
            return
        try:
            fn(*(args or ()))
        except TypeError:
            pass

    def _focus_search(self):
        tab = self._current_tab()
        edits = [e for e in tab.findChildren(QLineEdit)
                 if e.isVisible() and (e.placeholderText().startswith("🔍") or "such" in e.placeholderText().lower())]
        if edits:
            edits[0].setFocus()
            edits[0].selectAll()


def install_dialog_save(dlg):
    """Kürzel „Fenster speichern“ in einem Dialog: klickt den Haupt-Knopf (Speichern/Übernehmen) unten rechts."""
    if dlg.property("_hk"):
        return
    dlg.setProperty("_hk", True)
    seq = get("dialog_speichern")
    if not seq:
        return
    btns = [b for b in dlg.findChildren(QPushButton, "primary") if b.isVisible() or True]
    foot = [b for b in btns if b.parent() is not None and b.parent().objectName() == "dlgFoot"]
    target = (foot or btns or [None])[-1]
    if target is None:
        return
    sc = QShortcut(QKeySequence(seq), dlg)
    sc.setContext(Qt.WindowShortcut)
    sc.activated.connect(lambda: target.isEnabled() and target.click())
