"""Runden im Modus „Vorauslesen“ – `daten/verlauf/vorauslesen.csv` (privat, nicht im Repository).

Gleiches Format wie sessions.csv: UTF-8 mit BOM, Semikolon, Dezimalkomma (Excel-tauglich).
Eine Zeile je Runde mit mindestens einem Anschlag.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import config
from storage.history import DATE_FMT, _num, parse_num

READ_AHEAD_FILE = config.DATA_DIR / "verlauf" / "vorauslesen.csv"
COLUMNS = ["zeitpunkt", "einstellung", "wortliste", "zeit_s", "nur_klein", "min_laenge",
           "max_laenge", "tastatur", "woerter", "zeichen", "fehler", "anschlaege", "dauer_s",
           "apm", "genauigkeit_prozent"]


@dataclass(frozen=True)
class Round:
    when: datetime
    key: str              # Einstellung (ReadAheadSettings.record_key)
    label: str            # lesbare Einstellung, z. B. „deutsch · 1 min · klein“
    keyboard: str
    words: int
    errors: int
    duration_s: float
    cpm: float
    accuracy: float


@dataclass(frozen=True)
class SettingSummary:
    key: str
    label: str
    rounds: int           # 0 = nur ein älterer Bestwert ohne gespeicherte Runden
    best_cpm: float
    avg_cpm: float | None
    avg_accuracy: float | None
    last: datetime | None


def append(result, settings, keyboard: str = "", when: datetime | None = None,
           path: Path = READ_AHEAD_FILE) -> bool:
    """Runde anhängen (result: ReadAheadResult, settings: ReadAheadSettings)."""
    if not result.keystrokes:
        return False
    row = {
        "zeitpunkt": (when or datetime.now()).strftime(DATE_FMT),
        "einstellung": settings.record_key,
        "wortliste": settings.wordlist,
        "zeit_s": str(settings.time_limit_s),
        "nur_klein": "ja" if settings.lowercase else "nein",
        "min_laenge": str(settings.min_len),
        "max_laenge": str(settings.max_len),
        "tastatur": keyboard,
        "woerter": str(result.words_done),
        "zeichen": str(result.chars_done),
        "fehler": str(result.errors),
        "anschlaege": str(result.keystrokes),
        "dauer_s": _num(result.duration_s),
        "apm": _num(result.cpm),
        "genauigkeit_prozent": _num(result.accuracy),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        new = not path.exists() or path.stat().st_size == 0
        with path.open("a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS, delimiter=";")
            if new:
                w.writeheader()
            w.writerow(row)
        return True
    except OSError:
        return False


def describe_key(key: str) -> str:
    """„deutsch.txt|60|1|5-0“ -> „deutsch · 1 min · klein · ab 5 Buchst.“"""
    try:
        wordlist, secs, lower, lens = key.split("|")
        lo, hi = (int(x) for x in lens.split("-"))
        secs_i = int(secs)
    except ValueError:
        return key
    parts = [wordlist.removesuffix(".txt"),
             f"{secs_i} s" if secs_i < 60 or secs_i % 60 else f"{secs_i // 60} min"]
    if lower == "1":
        parts.append("klein")
    if lo or hi:
        lo = lo or 1
        parts.append(f"{lo}–{hi} Buchst." if hi else f"ab {lo} Buchst.")
    return " · ".join(parts)


def load(path: Path = READ_AHEAD_FILE) -> list[Round]:
    """Alle Runden, älteste zuerst."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f, delimiter=";"))
    except (OSError, csv.Error, UnicodeDecodeError):
        return []
    out = []
    for r in rows:
        try:
            when = datetime.strptime(r["zeitpunkt"], DATE_FMT)
        except (KeyError, ValueError):
            continue
        key = r.get("einstellung", "")
        out.append(Round(when, key, describe_key(key), r.get("tastatur", ""),
                         int(r.get("woerter") or 0), int(r.get("fehler") or 0),
                         parse_num(r.get("dauer_s", "")), parse_num(r.get("apm", "")),
                         parse_num(r.get("genauigkeit_prozent", ""))))
    return out


def summarize(rounds: list[Round], legacy: dict[str, float] | None = None) -> list[SettingSummary]:
    """Je Einstellung: Runden, Bestwert, Durchschnitt, zuletzt gespielt.
    legacy: Bestwerte aus der Zeit vor dem Rundenverlauf (einstellungen.json)."""
    by_key: dict[str, list[Round]] = {}
    for r in rounds:
        by_key.setdefault(r.key, []).append(r)
    out = []
    for key, rs in by_key.items():
        counted = [r for r in rs if r.words > 0]
        best = max([r.cpm for r in counted] + [(legacy or {}).get(key, 0.0)], default=0.0)
        out.append(SettingSummary(
            key, describe_key(key), len(rs), best,
            sum(r.cpm for r in rs) / len(rs),
            sum(r.accuracy for r in rs) / len(rs),
            max(r.when for r in rs)))
    for key, best in (legacy or {}).items():
        if key not in by_key:
            out.append(SettingSummary(key, describe_key(key), 0, float(best), None, None, None))
    out.sort(key=lambda s: (s.last or datetime.min), reverse=True)
    return out
