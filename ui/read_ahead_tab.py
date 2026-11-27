"""Reiter „Vorauslesen“: Einstellungen für den Gedächtnis-Modus (Wort lesen, vorheriges tippen)."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QGroupBox, QHBoxLayout,
                               QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget)

import config
from core.text_source import TextLibrary
from ui.widgets import CUSTOM, fit_combo, fmt_preset, plain_spin

TIME_PRESETS = (30, 60, 120, 300)

EXPLANATION = (
    "So funktioniert es: Nach einem Tastendruck läuft ein Countdown von 3 Sekunden, "
    "dabei steht schon das erste Wort da – merken Sie es sich. Danach erscheint das "
    "nächste Wort, und Sie tippen das vorherige aus dem Gedächtnis (mit Leertaste "
    "abschließen). Sie lesen also immer ein Wort voraus.\n\n"
    "Bei einem Fehler blinkt die Anzeige rot, das angefangene Wort wird gelöscht und das "
    "gesuchte Wort eingeblendet. Backspace gibt es hier nicht – es zählt nur, was auf "
    "Anhieb sitzt.\n\n"
    "Gewertet werden nur fertige Wörter. Die Runden erscheinen nicht im Verlauf, in den "
    "Highscores oder in der Statistik; der Bestwert je Einstellung wird hier gespeichert.")


@dataclass(frozen=True)
class ReadAheadSettings:
    wordlist: str
    time_limit_s: int
    lowercase: bool
    min_len: int
    max_len: int

    @property
    def record_key(self) -> str:
        """Bestwerte getrennt je Kombination aus Liste, Zeit und Filtern."""
        return (f"{self.wordlist}|{self.time_limit_s}|{int(self.lowercase)}|"
                f"{self.min_len}-{self.max_len}")

    def describe(self) -> str:
        parts = [self.wordlist.removesuffix(".txt"), fmt_preset(self.time_limit_s)]
        if self.lowercase:
            parts.append("klein")
        if self.min_len or self.max_len:
            lo = self.min_len or 1
            parts.append(f"{lo}–{self.max_len} Buchst." if self.max_len else f"ab {lo} Buchst.")
        return " · ".join(parts)


class ReadAheadTab(QWidget):
    start_requested = Signal(object)     # ReadAheadSettings

    def __init__(self, library: TextLibrary, parent=None) -> None:
        super().__init__(parent)
        self.library = library

        self.wordlist_combo = QComboBox()
        self.lower_check = QCheckBox("nur Kleinbuchstaben, ohne Satzzeichen")
        self.min_spin, self.max_spin = QSpinBox(), QSpinBox()
        for spin, prefix in ((self.min_spin, "min. "), (self.max_spin, "max. ")):
            spin.setRange(0, 30)
            spin.setSpecialValueText(prefix + "egal")
            spin.setPrefix(prefix)
            spin.setSuffix(" Buchst.")
        self.time_combo = QComboBox()
        for s in TIME_PRESETS:
            self.time_combo.addItem(fmt_preset(s), s)
        self.time_combo.addItem(CUSTOM, None)
        self.time_combo.setCurrentIndex(TIME_PRESETS.index(60))
        self.time_spin = QSpinBox()
        self.time_spin.setRange(10, 3600)
        self.time_spin.setValue(90)
        self.time_spin.setSuffix(" s")
        self.time_combo.currentIndexChanged.connect(self._refresh)

        box = QGroupBox("Vorauslesen – Wort merken, vorheriges tippen")
        g = QGridLayout(box)
        g.addWidget(QLabel("Wortliste"), 0, 0)
        g.addWidget(self.wordlist_combo, 0, 1)
        g.addWidget(QLabel("Filter"), 1, 0)
        g.addWidget(self.lower_check, 1, 1, 1, 2)
        g.addWidget(QLabel("Wortlänge"), 2, 0)
        g.addWidget(self.min_spin, 2, 1)
        g.addWidget(self.max_spin, 2, 2)
        g.addWidget(QLabel("Zeit"), 3, 0)
        g.addWidget(self.time_combo, 3, 1)
        g.addWidget(self.time_spin, 3, 2)
        g.setColumnStretch(3, 1)

        explain = QLabel(EXPLANATION)
        explain.setObjectName("Hint")
        explain.setWordWrap(True)

        self.start_btn = QPushButton("Start Vorauslesen  (Enter)")
        self.start_btn.setObjectName("StartButton")
        self.start_btn.clicked.connect(self.try_start)

        left = QVBoxLayout()
        left.addWidget(box)
        left.addStretch(1)
        right = QVBoxLayout()
        right.addWidget(explain)
        right.addStretch(1)
        right.addWidget(self.start_btn)
        outer = QHBoxLayout(self)
        outer.addLayout(left, 11)
        outer.addSpacing(12)
        outer.addLayout(right, 9)

        fit_combo(self.time_combo)
        for spin in (self.min_spin, self.max_spin, self.time_spin):
            plain_spin(spin)
        self.set_library(library)
        self._refresh()

    def set_library(self, library: TextLibrary) -> None:
        self.library = library
        current = self.wordlist_combo.currentData() or library.wordlist_name
        self.wordlist_combo.blockSignals(True)
        self.wordlist_combo.clear()
        for name in library.wordlist_names:
            self.wordlist_combo.addItem(name.removesuffix(".txt"), name)
        self.wordlist_combo.setCurrentIndex(max(0, self.wordlist_combo.findData(current)))
        self.wordlist_combo.blockSignals(False)
        fit_combo(self.wordlist_combo)
        self.start_btn.setEnabled(bool(library.wordlist_names))

    def _refresh(self) -> None:
        self.time_spin.setVisible(self.time_combo.currentData() is None)

    def current_settings(self) -> ReadAheadSettings:
        lo, hi = self.min_spin.value(), self.max_spin.value()
        if hi and lo > hi:
            lo, hi = hi, lo
        return ReadAheadSettings(
            wordlist=self.wordlist_combo.currentData() or "",
            time_limit_s=self.time_combo.currentData() or self.time_spin.value(),
            lowercase=self.lower_check.isChecked(),
            min_len=lo, max_len=hi)

    def apply(self, s: ReadAheadSettings) -> None:
        """Zuletzt benutzte Einstellungen wiederherstellen."""
        self.wordlist_combo.setCurrentIndex(max(0, self.wordlist_combo.findData(s.wordlist)))
        idx = self.time_combo.findData(s.time_limit_s)
        if idx < 0:
            idx = self.time_combo.count() - 1
            self.time_spin.setValue(s.time_limit_s)
        self.time_combo.setCurrentIndex(idx)
        self.lower_check.setChecked(s.lowercase)
        self.min_spin.setValue(s.min_len)
        self.max_spin.setValue(s.max_len)
        self._refresh()

    def try_start(self) -> None:
        if self.start_btn.isEnabled():
            self.start_requested.emit(self.current_settings())
