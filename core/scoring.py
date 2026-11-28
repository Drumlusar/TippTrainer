"""Punktewertung: Geschwindigkeit mit Strafe für stehen gebliebene Fehler.

    Punkte = (Zeichen im Text − Strafe × stehende Fehler) / Minuten,   nie unter 0

„Zeichen im Text“ sind die Zeichen des fertigen Ergebnisses (nicht die Anschläge).
Ausgebesserte Fehler kosten keine Punkte – nur die Zeit, die das Ausbessern braucht,
und die senkt das Tempo ohnehin. Gelöschte und neu getippte Zeichen zählen nicht doppelt.

Beispiel: 300 Zeichen in 1 Minute, Strafe 10
          - 10 Fehler gemacht, alle ausgebessert -> 300 Punkte
          - davon 4 stehen geblieben             -> (300 − 40) / 1 = 260 Punkte
"""
from __future__ import annotations

import config


def score(chars: int, errors: int, duration_s: float,
          penalty: int = config.SCORE_PENALTY) -> float:
    """chars: Zeichen im fertigen Text; errors: nicht ausgebesserte Fehler."""
    if chars <= 0:
        return 0.0
    minutes = max(duration_s, config.MIN_DIVISOR_S) / 60
    return max(0.0, (chars - penalty * errors) / minutes)


def result_score(result, penalty: int = config.SCORE_PENALTY) -> float:
    """Punkte einer Runde (SessionResult)."""
    return score(result.typed_chars, result.errors, result.duration_s, penalty)
