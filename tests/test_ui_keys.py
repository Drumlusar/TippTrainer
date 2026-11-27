"""Tastenzuordnung der Tippansicht. Wird übersprungen, wenn PySide6 fehlt."""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, Qt          # noqa: E402
from PySide6.QtGui import QKeyEvent            # noqa: E402

from ui.typing_view import key_to_input       # noqa: E402

K, M = Qt.Key, Qt.KeyboardModifier


def ev(key, text="", mods=M.NoModifier, repeat=False):
    return QKeyEvent(QEvent.Type.KeyPress, key, mods, text, repeat)


@pytest.mark.parametrize("event, erwartet", [
    (ev(K.Key_A, "a"), "a"),
    (ev(K.Key_A, "A", M.ShiftModifier), "A"),
    (ev(K.Key_A, "ä"), "ä"),
    (ev(K.Key_Space, " "), " "),
    (ev(K.Key_Return), "\n"),
    (ev(K.Key_Enter), "\n"),
    (ev(K.Key_Backspace), "BACKSPACE"),
    (ev(K.Key_A, "a", M.ControlModifier), None),                 # Strg/Cmd+A
    (ev(K.Key_Q, "@", M.ControlModifier | M.AltModifier), "@"),  # Windows-AltGr
    (ev(K.Key_L, "@", M.AltModifier), "@"),                      # Mac: Option+L
    (ev(K.Key_A, "a", M.MetaModifier), None),                    # Mac: Ctrl+A
    (ev(K.Key_A, "a", repeat=True), None),                       # gehaltene Taste
    (ev(K.Key_Backspace, repeat=True), "BACKSPACE"),             # gehaltenes Backspace ok
    (ev(K.Key_Tab, "\t"), None),
    (ev(K.Key_Shift), None),
])
def test_tastenzuordnung(event, erwartet):
    assert key_to_input(event) == erwartet


@pytest.mark.parametrize("text, mods, erwartet", [
    ("A", M.NoModifier, True),          # groß ohne Shift -> Feststelltaste an
    ("a", M.NoModifier, False),
    ("A", M.ShiftModifier, False),
    ("a", M.ShiftModifier, True),       # klein mit Shift -> Feststelltaste an
    ("Ä", M.NoModifier, True),
    ("ß", M.NoModifier, None),          # kein Großbuchstabe -> unbekannt
    ("1", M.NoModifier, None),
    (" ", M.NoModifier, None),
])
def test_feststelltaste_erkennen(text, mods, erwartet):
    from ui.typing_view import caps_from_event
    assert caps_from_event(text, mods) is erwartet


@pytest.mark.parametrize("mac, mods, erwartet", [
    (True, M.AltModifier, "DEL_WORD"),          # Mac ⌥⌫
    (True, M.ControlModifier, "DEL_LINE"),      # Mac ⌘⌫ (Qt: ⌘ = Control)
    (True, M.MetaModifier, "DEL_WORD"),         # Mac Ctrl+⌫ (Qt: Ctrl = Meta) -> Wort
    (False, M.ControlModifier, "DEL_WORD"),     # Windows Strg+⌫
    (False, M.AltModifier, "DEL_WORD"),
    (False, M.ControlModifier | M.AltModifier, "DEL_WORD"),
])
def test_loesch_kombinationen(mac, mods, erwartet):
    assert key_to_input(ev(K.Key_Backspace, mods=mods), True, mac) == erwartet
    assert key_to_input(ev(K.Key_Backspace, mods=mods), False, mac) is None   # abgeschaltet
