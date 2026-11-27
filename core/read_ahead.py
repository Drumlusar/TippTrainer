"""Modus „Vorauslesen“: Ein Wort lesen, das vorherige aus dem Gedächtnis tippen.

Ablauf:
  1. Start per Tastendruck -> Countdown (3 s). Währenddessen steht schon das erste Wort da.
  2. Nach dem Countdown wechselt die Anzeige auf das zweite Wort; getippt wird das erste
     (das man sich gemerkt hat). Immer: angezeigt = Wort i+1, zu tippen = Wort i.
  3. Ein Wort gilt mit der Leertaste als fertig.
  4. Fehler (falsches Zeichen oder Leertaste zu früh): Das angefangene Wort wird gelöscht
     und muss neu getippt werden; die Oberfläche blinkt rot und zeigt das gesuchte Wort.
  5. Nach Ablauf der Zeit: Auswertung.

Beispiel mit den Wörtern „Haus Baum Tisch“:
  Countdown, Anzeige „Haus“ -> Anzeige „Baum“, tippen „Haus␣“ -> Anzeige „Tisch“, tippen „Baum␣“ …
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

COUNTDOWN_S = 3.0

WAITING, COUNTDOWN, RUNNING, ENDED = "wartet", "countdown", "läuft", "beendet"
OK, WORD_DONE, WRONG, IGNORED = "ok", "wort_fertig", "falsch", "ignoriert"


@dataclass(frozen=True)
class ReadAheadResult:
    words_done: int          # fehlerfrei abgeschlossene Wörter
    chars_done: int          # deren Zeichen inkl. Leertaste
    errors: int              # Fehler (je Fehler wurde ein Wort zurückgesetzt)
    keystrokes: int          # alle Anschläge (ohne ignorierte)
    duration_s: float

    @property
    def cpm(self) -> float:
        """Tempo: nur fertige Wörter zählen (A/min)."""
        return self.chars_done / self.duration_s * 60 if self.duration_s > 0 else 0.0

    @property
    def accuracy(self) -> float:
        """Anteil richtiger Anschläge in Prozent."""
        if not self.keystrokes:
            return 100.0
        return (self.keystrokes - self.errors) / self.keystrokes * 100


class ReadAheadSession:
    def __init__(self, next_words: Callable[[], list[str]], time_limit_s: float,
                 clock: Callable[[], float] = time.monotonic,
                 countdown_s: float = COUNTDOWN_S) -> None:
        """next_words: liefert bei jedem Aufruf weitere Wörter (beliebig oft)."""
        self._next_words = next_words
        self.time_limit_s = time_limit_s
        self.countdown_s = countdown_s
        self.clock = clock
        self.state = WAITING
        self.words: list[str] = []
        self.index = 0               # Wort, das gerade getippt wird
        self.typed = ""
        self.words_done = 0
        self.chars_done = 0
        self.errors = 0
        self.keystrokes = 0
        self.last_wrong: str | None = None   # Wort, bei dem zuletzt ein Fehler war (Hinweis)
        self._countdown_at = 0.0
        self._started_at = 0.0
        self._ended_at = 0.0
        self._fill(3)

    def _fill(self, ahead: int) -> None:
        while len(self.words) < self.index + ahead:
            more = [w for w in self._next_words() if w]
            if not more:
                raise ValueError("Die Wortquelle liefert keine Wörter.")
            self.words.extend(more)

    def _now(self, now: float | None) -> float:
        return self.clock() if now is None else now

    # --- Anzeige -------------------------------------------------------------------------

    @property
    def shown_word(self) -> str:
        """Das Wort, das gerade zu sehen ist (zum Merken)."""
        if self.state in (WAITING, COUNTDOWN):
            return self.words[0]
        return self.words[self.index + 1]

    @property
    def target_word(self) -> str | None:
        """Das Wort, das gerade aus dem Gedächtnis getippt wird."""
        return self.words[self.index] if self.state == RUNNING else None

    def countdown_left(self, now: float | None = None) -> float:
        return max(0.0, self.countdown_s - (self._now(now) - self._countdown_at))

    def time_left(self, now: float | None = None) -> float:
        if self.state == ENDED:
            return 0.0
        if self.state != RUNNING:
            return self.time_limit_s
        return max(0.0, self.time_limit_s - (self._now(now) - self._started_at))

    def elapsed(self, now: float | None = None) -> float:
        if self.state == RUNNING:
            return self._now(now) - self._started_at
        if self.state == ENDED:
            return self._ended_at - self._started_at
        return 0.0

    # --- Ablauf ------------------------------------------------------------------------

    def start(self, now: float | None = None) -> None:
        """Tastendruck im Wartezustand: Countdown beginnt."""
        if self.state == WAITING:
            self.state = COUNTDOWN
            self._countdown_at = self._now(now)

    def tick(self, now: float | None = None) -> None:
        """Regelmäßig aufrufen: Countdown -> Laufen, Zeit abgelaufen -> Ende."""
        now = self._now(now)
        if self.state == COUNTDOWN and now - self._countdown_at >= self.countdown_s:
            self.state = RUNNING
            self._started_at = self._countdown_at + self.countdown_s
            self._fill(2)
        if self.state == RUNNING and now - self._started_at >= self.time_limit_s:
            self.state = ENDED
            self._ended_at = self._started_at + self.time_limit_s

    def stop(self, now: float | None = None) -> None:
        """Vorzeitig beenden (Auswertung bis jetzt)."""
        if self.state == RUNNING:
            self.state = ENDED
            self._ended_at = self._now(now)

    def on_char(self, ch: str, now: float | None = None) -> str:
        self.tick(now)
        if self.state != RUNNING:
            return IGNORED
        word = self.words[self.index]
        if ch == " ":
            if not self.typed:
                return IGNORED                         # Leertaste vor dem Wort: nichts tun
            self.keystrokes += 1
            if self.typed == word:
                self.words_done += 1
                self.chars_done += len(word) + 1
                self.index += 1
                self.typed = ""
                self.last_wrong = None
                self._fill(2)
                return WORD_DONE
            return self._wrong(word)                   # Leertaste zu früh
        self.keystrokes += 1
        if len(self.typed) < len(word) and word[len(self.typed)] == ch:
            self.typed += ch
            return OK
        return self._wrong(word)

    def _wrong(self, word: str) -> str:
        self.errors += 1
        self.typed = ""                                # Wort von vorn
        self.last_wrong = word
        return WRONG

    def result(self) -> ReadAheadResult:
        return ReadAheadResult(self.words_done, self.chars_done, self.errors, self.keystrokes,
                               self.elapsed())
