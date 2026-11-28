"""Rundenverlauf des Modus „Vorauslesen“."""
from datetime import datetime

from core.read_ahead import ReadAheadResult
from storage import read_ahead_store as ras


class S:                       # schlanker Ersatz für ReadAheadSettings
    def __init__(self, wordlist="deutsch.txt", t=60, lower=True, lo=0, hi=0):
        self.wordlist, self.time_limit_s, self.lowercase, self.min_len, self.max_len = \
            wordlist, t, lower, lo, hi

    @property
    def record_key(self):
        return f"{self.wordlist}|{self.time_limit_s}|{int(self.lowercase)}|{self.min_len}-{self.max_len}"


def test_speichern_laden_und_zusammenfassen(tmp_path):
    p = tmp_path / "v.csv"
    assert ras.append(ReadAheadResult(10, 60, 2, 70, 60.0), S(), "standard",
                      datetime(2026, 11, 27, 10), p)
    assert ras.append(ReadAheadResult(20, 120, 0, 120, 60.0), S(), "standard",
                      datetime(2026, 11, 27, 11), p)
    assert ras.append(ReadAheadResult(5, 40, 1, 45, 30.0), S(t=30, lo=5), "",
                      datetime(2026, 11, 26, 9), p)
    assert not ras.append(ReadAheadResult(0, 0, 0, 0, 60.0), S(), "", None, p)   # nichts getippt
    rounds = ras.load(p)
    assert len(rounds) == 3 and rounds[1].cpm == 120.0 and rounds[0].errors == 2
    legacy = {"deutsch.txt|60|1|0-0": 300.0, "englisch.txt|60|0|0-0": 150.0}
    sums = ras.summarize(rounds, legacy)
    first = sums[0]                                  # zuletzt gespielt zuerst
    assert first.label == "deutsch · 1 min · klein"
    assert first.rounds == 2 and first.best_cpm == 300.0          # älterer Bestwert zählt mit
    assert first.avg_cpm == 90.0
    assert sums[1].label == "deutsch · 30 s · klein · ab 5 Buchst."
    assert sums[-1].rounds == 0 and sums[-1].best_cpm == 150.0    # nur älterer Bestwert


def test_beschreibung():
    assert ras.describe_key("deutsch_250k.txt|90|0|10-14") == "deutsch_250k · 90 s · 10–14 Buchst."
    assert ras.describe_key("kaputt") == "kaputt"
