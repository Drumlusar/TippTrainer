"""Reiter „Statistik“: Problemzeichen, Verwechslungen, Problemwörter, Tastaturansicht.

Datenbasis: Texte und Zufällige Wörter (keine Phrasen, keine per Esc abgebrochenen
Runden), tageweise summiert in `daten/verlauf/statistik.json`.
Häkchen in den Tabellen + „Auswahl als Phrasen-Preset …“ legt ein Übungs-Preset an.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QHeaderView, QInputDialog,
                               QLabel, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
                               QToolTip, QVBoxLayout, QWidget)

import config
from core import char_stats as cs
from storage.presets import PresetStore
from storage.stats_store import StatsStore
from core.keyboard_layout import HEIGHT_UNITS, MODIFIERS, WIDTH_UNITS, get_layout
from ui import theme
from ui.highscore_tab import SortItem, make_table
from ui.widgets import fill_keyboard_combo, fit_combo

PERIODS = [("Letzte 7 Tage", 7), ("Letzte 30 Tage", 30), ("Gesamt", None)]
KEY_MODES = ["Tastatur: Fehlerquote in %", "Tastatur: Tempo, % langsamer als Ø"]


KEY_NAMES = {"space": "Leertaste", "enter": "Enter"}
MAX_WORDS = 300          # mehr Problemwörter machen die Tabelle nur langsam, nicht nützlicher


def _bulk_fill(table, fill) -> None:
    """Tabelle in einem Rutsch füllen. Ohne das berechnet Qt bei jeder Zelle die
    Spaltenbreiten neu (bei ~1000 Wörtern dauert das viele Sekunden)."""
    header = table.horizontalHeader()
    modes = [header.sectionResizeMode(c) for c in range(table.columnCount())]
    table.setUpdatesEnabled(False)
    for c in range(table.columnCount()):
        header.setSectionResizeMode(c, QHeaderView.ResizeMode.Interactive)
    try:
        fill()
    finally:
        for c, mode in enumerate(modes):
            header.setSectionResizeMode(c, mode)
        table.setUpdatesEnabled(True)


def _fitting_font(base: QFont, text: str, max_width: float, start_px: int) -> QFont:
    """Schrift für `text`, höchstens start_px groß und nicht breiter als max_width."""
    font = QFont(base)
    px = max(7, start_px)
    while True:
        font.setPixelSize(px)
        if px <= 7 or QFontMetricsF(font).horizontalAdvance(text) <= max_width:
            return font
        px -= 1


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(round(a.red() + (b.red() - a.red()) * t),
                  round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t))


class KeyboardHeatmap(QWidget):
    """Tastatur im gewählten Layout; Tasten nach Fehlerquote bzw. Verlangsamung eingefärbt
    (eine Farbe, dunkel = unauffällig, kräftig = auffällig). Tooltip mit Zahlen."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumHeight(170)
        self.setMaximumHeight(280)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.mode = 0
        self.keys: dict[str, cs.Group] = {}
        self.avg_ms: float | None = None
        self._rects: dict[str, QRectF] = {}
        self.layout = get_layout("qwertz")

    def set_data(self, keys: dict[str, cs.Group], avg_ms: float | None, mode: int) -> None:
        self.keys, self.avg_ms, self.mode = keys, avg_ms, mode
        self.update()

    def _value(self, g: cs.Group | None) -> tuple[float | None, str]:
        """(Intensität 0–1 oder None = zu wenig Daten, kurzer Text auf der Taste)."""
        if g is None or g.keys < config.STATS_MIN_KEYS:
            return None, ""
        if self.mode == 0:
            return g.error_rate / 15, f"{g.error_rate:.0f}"           # 15 % = volle Farbe
        if g.avg_ms is None or not self.avg_ms:
            return None, ""
        pct = (g.avg_ms / self.avg_ms - 1) * 100
        return pct / 60, f"{pct:+.0f}"                                # +60 % = volle Farbe

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        size = min((self.width() - 10) / WIDTH_UNITS, (self.height() - 10) / HEIGHT_UNITS)
        gap = size * 0.1
        left = (self.width() - WIDTH_UNITS * size) / 2
        top = (self.height() - HEIGHT_UNITS * size) / 2
        label_font = QFont(self.font())
        label_font.setPixelSize(max(9, int(size * 0.32)))
        high = theme.color("error" if self.mode == 0 else "accent")
        key_base, key_nodata = theme.color("surface"), theme.color("key_nodata")
        self._rects = {}

        for k in self.layout.keys:
            if k.id in MODIFIERS:                     # Shift, Tab … werden nicht ausgewertet
                continue
            rect = QRectF(left + k.x * size + gap / 2, top + k.y * size + gap / 2,
                          k.w * size - gap, k.h * size - gap)
            self._rects[k.id] = rect
            intensity, text = self._value(self.keys.get(k.id))
            color = key_nodata if intensity is None else _mix(key_base, high, intensity)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(rect, 4, 4)
            dark_text = intensity is not None and intensity > 0.6
            p.setPen(theme.color("accent_ink") if dark_text
                     else theme.color("ink" if intensity is not None else "dim"))
            p.setFont(label_font)
            label = KEY_NAMES.get(k.id, k.label)
            p.drawText(rect.adjusted(4, 1, -3, -2), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, label)
            if text:
                # Wert unten rechts, Schrift so weit verkleinert, dass er in die Taste passt
                p.setFont(_fitting_font(self.font(), text, rect.width() - 6, int(size * 0.34)))
                p.drawText(rect.adjusted(3, 2, -3, -2), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, text)
        p.end()

    def mouseMoveEvent(self, event) -> None:
        pos = QPointF(event.position())
        for key, rect in self._rects.items():
            if rect.contains(pos):
                g = self.keys.get(key)
                k = self.layout.key_by_id.get(key)
                name = KEY_NAMES.get(key, k.label if k else key)
                if g is None or g.keys == 0:
                    tip = f"{name}: noch keine Daten"
                else:
                    tempo = f"{g.avg_ms:.0f} ms" if g.avg_ms else "–"
                    tip = (f"{name}  (Groß/Klein und Shift-Zeichen zusammen)\n"
                           f"{g.keys} Anschläge · {g.mistakes} Fehler ({g.error_rate:.1f} %) · {tempo}")
                QToolTip.showText(event.globalPosition().toPoint(), tip, self)
                return
        QToolTip.hideText()


class StatsTab(QWidget):
    preset_saved = Signal(str)

    def __init__(self, store: StatsStore, presets: PresetStore, parent=None) -> None:
        super().__init__(parent)
        self.store = store
        self.presets = presets

        self.period_combo = QComboBox()
        for label, days in PERIODS:
            self.period_combo.addItem(label, days)
        self.key_combo = QComboBox()
        self.key_combo.addItems(KEY_MODES)
        self.kb_combo = QComboBox()                # Tastatur (Standard: die aktive)
        self.kb_combo.setToolTip("Statistik einer Tastatur oder aller zusammen")
        self._keyboards: list = []
        self._active_layout = "qwertz"
        self._stats, self._avg = cs.Stats(), None          # zuletzt geladene Daten
        for combo in (self.period_combo, self.kb_combo):
            fit_combo(combo)
            combo.currentIndexChanged.connect(self.refresh)
        fit_combo(self.key_combo)
        self.key_combo.currentIndexChanged.connect(self._update_heatmap)   # Tabellen bleiben
        self.summary = QLabel()
        self.summary.setObjectName("Hint")
        self.summary.setWordWrap(True)
        top = QHBoxLayout()
        top.addWidget(self.kb_combo)
        top.addWidget(self.period_combo)
        top.addWidget(self.key_combo)
        top.addStretch(1)

        self.keyboard = KeyboardHeatmap()

        self.chars = make_table(["", "Zeichen", "Anz.", "Fehler", "Tempo", "vs. Ø"], 1)
        self.chars.setToolTip(f"Zeichen erscheinen ab {config.STATS_MIN_KEYS} Anschlägen. "
                              "Tempo = Zeit seit dem vorigen Anschlag (Pausen über "
                              f"{config.STATS_PAUSE_S:.0f} s zählen nicht).")
        self.confusions = make_table(["Soll", "Ist", "Anz."], 1)
        self.words = make_table(["", "Wort", "Anz.", "Fehler", "Quote"], 1)
        self.words.setToolTip("Anz. = Vorkommen, Fehler = davon mit mindestens einem Fehler "
                              f"(auch korrigiert). Gezeigt werden die {MAX_WORDS} Wörter mit "
                              "den meisten Fehlern.")
        self.confusions.setToolTip("Soll = erwartetes Zeichen, Ist = stattdessen getippt")
        for t in (self.chars, self.confusions, self.words):
            t.setSelectionMode(t.SelectionMode.NoSelection)
            t.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            t.setWordWrap(False)
            t.horizontalHeader().setMinimumSectionSize(30)

        def column(title: str, table) -> QVBoxLayout:
            lay = QVBoxLayout()
            lbl = QLabel(title)
            lbl.setObjectName("SectionLabel")
            lay.addWidget(lbl)
            lay.addWidget(table, 1)
            return lay

        tables = QHBoxLayout()
        tables.addLayout(column("Problemzeichen", self.chars), 11)
        tables.addLayout(column("Verwechslungen", self.confusions), 6)
        tables.addLayout(column("Problemwörter", self.words), 9)

        self.preset_btn = QPushButton("Auswahl als Phrasen-Preset …")
        self.preset_btn.clicked.connect(self._save_preset)
        self.clear_btn = QPushButton("Auswahl aufheben")
        self.clear_btn.clicked.connect(self._clear_checks)
        hint = QLabel("Häkchen bei Zeichen und Wörtern setzen, dann als Preset speichern "
                      "(Reiter Phrasen). Gezählt werden Texte und Zufällige Wörter, keine Phrasen.")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        bottom = QHBoxLayout()
        bottom.addWidget(hint, 1)
        bottom.addWidget(self.clear_btn)
        bottom.addWidget(self.preset_btn)

        # Inhalt in einer Scrollfläche: ist das Fenster zu klein, wird gescrollt statt
        # dass sich Tastatur und Tabellen überlappen
        inner = QWidget()
        inner.setObjectName("StatsInner")
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, 4, 0)
        for t in (self.chars, self.confusions, self.words):
            t.setMinimumHeight(190)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setWidget(inner)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        layout.addLayout(top)
        layout.addWidget(self.summary)
        layout.addWidget(self.keyboard, 2)
        layout.addLayout(tables, 3)
        layout.addLayout(bottom)

        self.chars.sortItems(3, Qt.SortOrder.DescendingOrder)
        self.words.sortItems(3, Qt.SortOrder.DescendingOrder)
        self.confusions.sortItems(2, Qt.SortOrder.DescendingOrder)

    # --- Daten ------------------------------------------------------------------------

    def set_keyboards(self, keyboards, active_id: str, active_layout: str,
                      select_active: bool = False) -> None:
        """Tastaturen für die Auswahl; beim ersten Aufruf (oder select_active) wird die
        aktive Tastatur gewählt – die Statistik ist dann standardmäßig getrennt."""
        first = self.kb_combo.count() == 0
        self._keyboards = list(keyboards)
        self._active_layout = active_layout
        if first or select_active:
            self.kb_combo.clear()
        fill_keyboard_combo(self.kb_combo, keyboards, select=active_id)
        self.refresh()

    def _layout_id(self) -> str:
        """Layout der gewählten Tastatur; bei „Alle Tastaturen“ das der aktiven."""
        kb = next((k for k in self._keyboards if k.id == self.kb_combo.currentData()), None)
        return kb.layout if kb else self._active_layout

    def _update_heatmap(self) -> None:
        """Nur die Tastaturansicht neu zeichnen (Wechsel Fehlerquote/Tempo)."""
        st, avg = self._stats, self._avg
        self.keyboard.set_data(cs.key_rows(st, self.keyboard.layout), avg,
                               self.key_combo.currentIndex())

    def refresh(self) -> None:
        self.keyboard.layout = get_layout(self._layout_id())
        st = self.store.load(self.period_combo.currentData(),
                             keyboard=self.kb_combo.currentData() if self.kb_combo.count() else None)
        avg = cs.overall_avg_ms(st)
        self._stats, self._avg = st, avg
        self._update_heatmap()

        total = sum(v[0] for v in st.chars.values())
        if total == 0:
            self.summary.setText("Noch keine Daten in diesem Zeitraum – einfach ein paar Texte "
                                 "oder Zufällige Wörter tippen.")
        else:
            mistakes = sum(v[1] for v in st.chars.values())
            upper, lower = cs.case_summary(st)

            def grp(g: cs.Group) -> str:
                ms = f", {g.avg_ms:.0f} ms" if g.avg_ms else ""
                return f"{g.error_rate:.1f} % Fehler{ms}" if g.keys else "–"
            first = f"{total} Anschläge · {mistakes / total * 100:.1f} % Fehler"
            if avg:
                first += f" · Ø {avg:.0f} ms pro Zeichen"
            self.summary.setText(f"{first}      Großbuchstaben: {grp(upper)}   ·   "
                                 f"Kleinbuchstaben: {grp(lower)}")

        for table, fill in ((self.chars, lambda: self._fill_chars(st, avg)),
                            (self.confusions, lambda: self._fill_confusions(st)),
                            (self.words, lambda: self._fill_words(st))):
            _bulk_fill(table, fill)

    def _check_item(self, value: str) -> SortItem:
        item = SortItem("", None)
        item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
        item.setCheckState(Qt.CheckState.Unchecked)
        item.setData(Qt.ItemDataRole.UserRole, value)
        return item

    def _fill_chars(self, st: cs.Stats, avg: float | None) -> None:
        t = self.chars
        rows = cs.char_rows(st)
        t.setSortingEnabled(False)
        t.setRowCount(len(rows))
        for r, row in enumerate(rows):
            slower = cs.slower_pct(row, avg)
            cells = [
                self._check_item(row.char),
                SortItem(cs.char_label(row.char, short=True), row.char),
                SortItem(str(row.keys), row.keys, True),
                SortItem(f"{row.error_rate:.1f} %", row.error_rate, True),
                SortItem(f"{row.avg_ms:.0f} ms" if row.avg_ms else "–", row.avg_ms, True),
                SortItem(f"{slower:+.0f} %" if slower is not None else "–", slower, True),
            ]
            if slower is not None and slower >= 25:
                cells[5].setForeground(theme.color("accent"))
            if row.error_rate >= 5:
                cells[3].setForeground(theme.color("error"))
            for c, item in enumerate(cells):
                t.setItem(r, c, item)
        t.setSortingEnabled(True)

    def _fill_confusions(self, st: cs.Stats) -> None:
        t = self.confusions
        rows = cs.confusion_rows(st)[:50]
        t.setSortingEnabled(False)
        t.setRowCount(len(rows))
        for r, (exp, typed, n) in enumerate(rows):
            for c, item in enumerate([SortItem(cs.char_label(exp, short=True), exp),
                                      SortItem(cs.char_label(typed, short=True), typed),
                                      SortItem(str(n), n, True)]):
                t.setItem(r, c, item)
        t.setSortingEnabled(True)

    def _fill_words(self, st: cs.Stats) -> None:
        t = self.words
        rows = cs.word_rows(st)[:MAX_WORDS]
        t.setSortingEnabled(False)
        t.setRowCount(len(rows))
        for r, (word, occ, bad) in enumerate(rows):
            rate = bad / occ * 100
            cells = [self._check_item(word), SortItem(word, word.lower()),
                     SortItem(str(occ), occ, True), SortItem(str(bad), bad, True),
                     SortItem(f"{rate:.0f} %", rate, True)]
            for c, item in enumerate(cells):
                t.setItem(r, c, item)
        t.setSortingEnabled(True)

    # --- Auswahl -> Preset ------------------------------------------------------------------

    def _checked(self) -> list[str]:
        out = []
        for t in (self.chars, self.words):
            for r in range(t.rowCount()):
                item = t.item(r, 0)
                if item and item.checkState() == Qt.CheckState.Checked:
                    value = item.data(Qt.ItemDataRole.UserRole)
                    if value not in (" ", "\n") and value not in out:
                        out.append(value)
        return out

    def _clear_checks(self) -> None:
        for t in (self.chars, self.words):
            for r in range(t.rowCount()):
                if t.item(r, 0):
                    t.item(r, 0).setCheckState(Qt.CheckState.Unchecked)

    def _save_preset(self) -> None:
        items = self._checked()
        if not items:
            QMessageBox.information(self, "Nichts ausgewählt",
                                    "Bitte zuerst Häkchen bei Zeichen oder Wörtern setzen.")
            return
        name, ok = QInputDialog.getText(self, "Phrasen-Preset speichern", "Name des Presets:",
                                        text="Problemstellen")
        name = name.strip()
        if not ok or not name:
            return
        if name in self.presets.names():
            answer = QMessageBox.question(self, "Preset überschreiben?",
                                          f"„{name}“ gibt es schon. Überschreiben?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        if self.presets.save(name, "\n".join(items)):
            self.preset_saved.emit(name)
            QMessageBox.information(self, "Gespeichert",
                                    f"Preset „{name}“ mit {len(items)} Einträgen gespeichert.\n"
                                    "Sie finden es im Reiter Phrasen.")
