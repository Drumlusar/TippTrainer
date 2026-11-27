"""Modus „Vorauslesen“: Wort lesen, vorheriges aus dem Gedächtnis tippen."""
import pytest

from core.read_ahead import (COUNTDOWN, ENDED, IGNORED, OK, RUNNING, WAITING, WORD_DONE,
                             WRONG, ReadAheadSession)


def make(words=("Haus", "Baum", "Tisch", "Stuhl"), limit=60.0):
    batch = list(words)
    return ReadAheadSession(lambda: batch, limit, clock=lambda: 0.0)


def tippe(s, text, now):
    return [s.on_char(ch, now) for ch in text]


def test_ablauf_countdown_und_wechsel():
    s = make()
    assert s.state == WAITING and s.shown_word == "Haus"
    s.start(now=10.0)
    s.tick(now=11.0)
    assert s.state == COUNTDOWN and s.shown_word == "Haus"      # erstes Wort schon sichtbar
    assert s.countdown_left(now=11.0) == pytest.approx(2.0)
    assert s.on_char("H", now=11.5) == IGNORED                   # im Countdown nicht tippen
    s.tick(now=13.0)
    assert s.state == RUNNING
    assert s.shown_word == "Baum" and s.target_word == "Haus"   # Anzeige wechselt
    tippe(s, "Haus", 14.0)
    assert s.on_char(" ", now=14.0) == WORD_DONE
    assert s.shown_word == "Tisch" and s.target_word == "Baum"


def test_fehler_setzt_wort_zurueck():
    s = make()
    s.start(0.0)
    s.tick(3.0)
    assert tippe(s, "Hau", 4.0) == [OK, OK, OK]
    assert s.on_char("z", now=4.0) == WRONG
    assert s.typed == "" and s.last_wrong == "Haus" and s.errors == 1
    tippe(s, "Haus ", 5.0)
    assert s.words_done == 1 and s.last_wrong is None


def test_leertaste_zu_frueh_und_vor_dem_wort():
    s = make()
    s.start(0.0)
    s.tick(3.0)
    assert s.on_char(" ", now=4.0) == IGNORED                    # leeres Wort: ignorieren
    tippe(s, "Ha", 4.0)
    assert s.on_char(" ", now=4.0) == WRONG                      # zu früh
    assert s.on_char("x", now=4.0) == WRONG
    assert s.errors == 2


def test_zu_viele_zeichen_sind_fehler():
    s = make()
    s.start(0.0)
    s.tick(3.0)
    tippe(s, "Haus", 4.0)
    assert s.on_char("e", now=4.0) == WRONG                       # „Hause“ statt „Haus“


def test_zeitablauf_und_auswertung():
    s = make(limit=30.0)
    s.start(0.0)
    s.tick(3.0)                                                 # Start bei t = 3
    tippe(s, "Haus ", 10.0)
    tippe(s, "Bx", 12.0)                                         # ein Fehler
    tippe(s, "Baum ", 20.0)
    s.tick(33.0)
    assert s.state == ENDED and s.on_char("T", now=34.0) == IGNORED
    r = s.result()
    assert (r.words_done, r.chars_done, r.errors, r.keystrokes) == (2, 10, 1, 12)
    assert r.duration_s == pytest.approx(30.0)
    assert r.cpm == pytest.approx(20.0)                          # 10 Zeichen in 30 s
    assert r.accuracy == pytest.approx(11 / 12 * 100)


def test_quelle_wird_nachgefuellt():
    calls = []

    def source():
        calls.append(1)
        return ["a", "b"]
    s = ReadAheadSession(source, 60.0, clock=lambda: 0.0)
    s.start(0.0)
    s.tick(3.0)
    for _ in range(5):
        tippe(s, s.target_word + " ", 4.0)
    assert s.words_done == 5 and len(calls) >= 3
