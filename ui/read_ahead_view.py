"""Spielansicht „Vorauslesen“: großes Wort zum Merken, darunter das, was man gerade tippt.

Zustände: Warten („Taste drücken“) -> Countdown 3-2-1 mit erstem Wort -> Laufen -> Auswertung.
Fehler: Anzeige blinkt kurz rot, das angefangene Wort wird gelöscht, das gesuchte Wort
wird als Hinweis eingeblendet, bis es richtig getippt ist.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QFontMetricsF, QKeyEvent, QPainter
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QSizePolicy, QStackedLayout,
                               QVBoxLayout, QWidget)

from core.read_ahead import COUNTDOWN, ENDED, RUNNING, WAITING, WRONG, ReadAheadSession
from ui import theme, units
from ui.result_view import Tile
from ui.typing_view import key_to_input

FLASH_S = 0.4
END_LOCK_S = 0.5


class WordPanel(QWidget):
    """Großes Wort auf einer Fläche, die bei Fehlern kurz rot aufblinkt."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.word = ""
        self.caption = ""
        self.countdown = ""
        self.point_size = 44
        self._flash_at = 0.0
        self.setMinimumHeight(220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def flash(self) -> None:
        self._flash_at = time.monotonic()
        self.update()

    def flashing(self) -> bool:
        return time.monotonic() - self._flash_at < FLASH_S

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.color("surface"))
        p.drawRoundedRect(rect, 12, 12)
        t = (time.monotonic() - self._flash_at) / FLASH_S
        if t < 1:                                         # roter Blitz, der verblasst
            p.setBrush(theme.color("error", int(170 * (1 - t))))
            p.drawRoundedRect(rect, 12, 12)

        small = QFont(self.font())
        small.setPixelSize(15)
        p.setFont(small)
        p.setPen(theme.color("muted"))
        p.drawText(rect.adjusted(0, 16, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                   self.caption)

        if self.countdown:
            cd = QFont(self.font())
            cd.setPixelSize(int(self.height() * 0.22))
            cd.setBold(True)
            p.setFont(cd)
            p.setPen(theme.color("accent"))
            p.drawText(rect.adjusted(0, 0, 0, -rect.height() * 0.42), Qt.AlignmentFlag.AlignCenter,
                       self.countdown)

        font = theme.mono_font(self.point_size)
        # sehr lange Wörter verkleinern, damit sie in die Fläche passen
        while font.pointSize() > 14:
            if QFontMetricsF(font).horizontalAdvance(self.word) <= rect.width() - 40:
                break
            font.setPointSize(font.pointSize() - 2)
        p.setFont(font)
        p.setPen(theme.color("ink"))
        word_rect = rect.adjusted(0, rect.height() * 0.18 if self.countdown else 0, 0, 0)
        p.drawText(word_rect, Qt.AlignmentFlag.AlignCenter, self.word)
        p.end()


class ReadAheadView(QWidget):
    menu_requested = Signal()
    restart_requested = Signal()
    finished = Signal(object)            # ReadAheadResult

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.session: ReadAheadSession | None = None
        self._ended_at = 0.0

        # --- Spiel ------------------------------------------------------------------------
        self.time_label = QLabel()
        self.time_label.setObjectName("LiveValue")
        self.live_label = QLabel()
        self.live_label.setObjectName("LiveValue")
        self.err_label = QLabel()
        self.err_label.setObjectName("LiveValue")
        bar = QHBoxLayout()
        bar.addWidget(self.time_label)
        bar.addStretch(1)
        bar.addWidget(self.live_label)
        bar.addStretch(1)
        bar.addWidget(self.err_label)

        self.panel = WordPanel()
        self.typed_label = QLabel()
        self.typed_label.setObjectName("ReadAheadTyped")
        self.typed_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint_label = QLabel()
        self.hint_label.setObjectName("ReadAheadHint")
        self.hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sp = self.hint_label.sizePolicy()
        sp.setRetainSizeWhenHidden(True)                  # Anzeige springt nicht
        self.hint_label.setSizePolicy(sp)
        foot = QLabel("Leertaste schließt ein Wort ab   ·   Esc = zurück zum Menü")
        foot.setObjectName("Hint")
        foot.setAlignment(Qt.AlignmentFlag.AlignCenter)

        play = QWidget()
        pl = QVBoxLayout(play)
        pl.addLayout(bar)
        pl.addWidget(self.panel, 1)
        pl.addSpacing(10)
        pl.addWidget(self.typed_label)
        pl.addWidget(self.hint_label)
        pl.addStretch(0)
        pl.addWidget(foot)

        # --- Auswertung --------------------------------------------------------------------
        self.end_title = QLabel("Zeit abgelaufen")
        self.end_title.setObjectName("ResultTitle")
        self.end_desc = QLabel()
        self.end_desc.setObjectName("Hint")
        self.record_label = QLabel()
        self.record_label.setObjectName("RecordBanner")
        self.record_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.t_words, self.t_speed = Tile("Wörter"), Tile("Tempo")
        self.t_err, self.t_acc = Tile("Fehler"), Tile("Genauigkeit")
        tiles = QHBoxLayout()
        for t in (self.t_words, self.t_speed, self.t_err, self.t_acc):
            tiles.addWidget(t)
        end_hint = QLabel("Leertaste / Enter = neue Runde   ·   Esc = Menü")
        end_hint.setObjectName("Hint")
        end_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        end = QWidget()
        el = QVBoxLayout(end)
        el.addStretch(1)
        el.addWidget(self.end_title, 0, Qt.AlignmentFlag.AlignHCenter)
        el.addWidget(self.end_desc, 0, Qt.AlignmentFlag.AlignHCenter)
        el.addSpacing(14)
        el.addLayout(tiles)
        el.addSpacing(10)
        el.addWidget(self.record_label)
        el.addStretch(1)
        el.addWidget(end_hint)

        self.pages = QStackedLayout(self)
        self.pages.addWidget(play)
        self.pages.addWidget(end)

        self.timer = QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self._on_tick)

    # --- Ablauf ------------------------------------------------------------------------

    def begin(self, session: ReadAheadSession, description: str, best_cpm: float | None,
              point_size: int = 44) -> None:
        self.session = session
        self.description = description
        self.best_cpm = best_cpm
        self.panel.point_size = point_size
        self.pages.setCurrentIndex(0)
        self._update()
        self.timer.start()
        self.setFocus()

    def _on_tick(self) -> None:
        s = self.session
        if s is None:
            return
        before = s.state
        s.tick()
        if s.state == ENDED and before != ENDED:
            self._show_end()
            return
        self._update()

    def _update(self) -> None:
        s = self.session
        p = self.panel
        u = units.unit()
        if s.state == WAITING:
            p.caption = ""
            p.countdown = ""
            p.word = "Taste drücken zum Starten"
            self.typed_label.setText("")
        elif s.state == COUNTDOWN:
            p.caption = "Merken Sie sich das erste Wort"
            p.countdown = str(int(s.countdown_left()) + 1)
            p.word = s.shown_word
            self.typed_label.setText("")
        else:
            p.caption = "Merken  ·  tippen Sie das vorherige Wort"
            p.countdown = ""
            p.word = s.shown_word
            self.typed_label.setText(f"Sie tippen:  {s.typed}▏")
        if s.last_wrong and s.state == RUNNING:
            self.hint_label.setText(f"Falsch – gesucht war: {s.last_wrong}")
            self.hint_label.show()
        else:
            self.hint_label.hide()
        left = s.time_left()
        self.time_label.setText(f"{int(left) // 60}:{int(left) % 60:02d}")
        el = s.elapsed()
        cpm = s.chars_done / el * 60 if el > 1 else 0
        self.live_label.setText(f"{s.words_done} Wörter  ·  {units.fmt(cpm)} {u}")
        self.err_label.setText(f"{s.errors} Fehler" if s.errors else "")
        p.update()

    def _show_end(self) -> None:
        self.timer.stop()
        s = self.session
        r = s.result()
        self.finished.emit(r)            # Hauptfenster speichert ggf. den Bestwert
        o = units.other()
        self.t_words.set(str(r.words_done))
        self.t_speed.set(units.fmt(r.cpm), f"{units.unit()} · {units.fmt(r.cpm, o, True)}")
        self.t_err.set(str(r.errors))
        self.t_acc.set(f"{r.accuracy:.1f} %")
        self.end_desc.setText(self.description)
        if self.best_cpm is None and r.words_done:
            self.record_label.setText("Erster Eintrag für diese Einstellung")
        elif self.best_cpm is not None and r.cpm > self.best_cpm:
            self.record_label.setText(f"Neuer Rekord!  (bisher {units.fmt(self.best_cpm, with_unit=True)})")
        elif self.best_cpm is not None:
            self.record_label.setText(f"Bestwert: {units.fmt(self.best_cpm, with_unit=True)}")
        else:
            self.record_label.setText("")
        self.record_label.setVisible(bool(self.record_label.text()))
        self._ended_at = time.monotonic()
        self.pages.setCurrentIndex(1)

    # --- Tasten ------------------------------------------------------------------------

    def keyPressEvent(self, event: QKeyEvent) -> None:
        s = self.session
        if s is None:
            return
        if event.key() == Qt.Key.Key_Escape:
            self.timer.stop()
            self.menu_requested.emit()
            return
        if s.state == ENDED:
            if time.monotonic() - self._ended_at < END_LOCK_S or event.isAutoRepeat():
                return                                   # nicht versehentlich weitertippen
            if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.restart_requested.emit()
            return
        if event.isAutoRepeat():
            return
        if s.state == WAITING:
            s.start()
            self._update()
            return
        value = key_to_input(event, combos=False)
        if value is None or value in ("BACKSPACE", "\n"):
            return                                       # kein Backspace in diesem Modus
        outcome = s.on_char(value)
        if outcome == WRONG:
            self.panel.flash()
        self._update()
