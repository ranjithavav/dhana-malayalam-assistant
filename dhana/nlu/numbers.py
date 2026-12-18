"""Read numbers from Malayalam / Manglish / English text: 'ഇരുപത്തഞ്ച്', 'anju', '25', 'നൂറ്റി ഇരുപത്' -> int."""
from __future__ import annotations

import re

from ..speak import _join_form, number_ml

_WORDS: dict[str, int] = {}
_JOINERS: dict[str, int] = {}  # forms that expect more to follow: നൂറ്റി, ആയിരത്തി, ലക്ഷത്തി


def _add(word: str, value: int) -> None:
    _WORDS.setdefault(word, value)
    if word.endswith("്"):
        _WORDS.setdefault(word[:-1] + "ു", value)   # അഞ്ച് -> അഞ്ചു (spoken form)
        _WORDS.setdefault(word[:-1], value)          # അഞ്ച് -> അഞ്ച


for _n in range(0, 100):
    _add(number_ml(_n), _n)
for _n in list(range(100, 1000, 100)) + list(range(1000, 11000, 1000)) + [100_000, 10_000_000]:
    w = number_ml(_n)
    _add(w, _n)
    _JOINERS.setdefault(_join_form(w), _n)
for _w, _v in {"ലക്ഷം": 100_000, "കോടി": 10_000_000, "ആയിരം": 1000, "നൂറ്": 100, "പൂജ്യം": 0, "അര": 0.5}.items():
    _add(_w, _v)

_ENGLISH = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30,
    "forty": 40, "fifty": 50, "sixty": 60, "hundred": 100, "thousand": 1000,
    # Manglish
    "onnu": 1, "randu": 2, "rendu": 2, "moonu": 3, "munnu": 3, "naalu": 4, "nalu": 4, "anju": 5,
    "aaru": 6, "aru": 6, "ezhu": 7, "ettu": 8, "onpathu": 9, "ombathu": 9, "pathu": 10, "pathinonnu": 11,
    "panthrandu": 12, "pathinanju": 15, "irupathu": 20, "irupathanju": 25, "muppathu": 30,
    "nalpathu": 40, "ambathu": 50, "anpathu": 50, "arupathu": 60, "nooru": 100, "aayiram": 1000,
    "ayiram": 1000, "laksham": 100_000, "kodi": 10_000_000,
}
_NUM_RE = re.compile(r"^-?\d+(?:[.,]\d+)?$")


def word_value(tok: str):
    tok = tok.strip().lower()
    if _NUM_RE.match(tok):
        return float(tok.replace(",", ".")) if ("." in tok or "," in tok) else int(tok)
    return _WORDS.get(tok, _ENGLISH.get(tok))


def find_numbers(text: str) -> list[float | int]:
    """All numbers in order. Joined forms ('നൂറ്റി ഇരുപത്തഞ്ച്') are combined into one number."""
    # split digits from glued Malayalam suffixes: "10മിനിറ്റ്" -> "10 മിനിറ്റ്"
    text = re.sub(r"([+*/×÷])", r" \1 ", text)  # "15+27" -> "15 + 27"
    text = re.sub(r"(\d)([^\d\s.,])", r"\1 \2", text)
    out: list[float | int] = []
    pending = 0  # value of joiner words waiting for the rest
    for tok in text.split():
        t = tok.strip("?!.,:;")
        if t in _JOINERS:
            pending += _JOINERS[t]
            continue
        v = word_value(t)
        if v is None:
            if pending:
                out.append(pending)
                pending = 0
            continue
        if pending:
            out.append(pending + v)
            pending = 0
        elif out and isinstance(v, int) and v in (100, 1000, 100_000, 10_000_000) and isinstance(out[-1], int) \
                and 0 < out[-1] < v and tok_is_word(t):
            out[-1] = out[-1] * v      # "anju nooru" -> 500
        else:
            out.append(v)
    if pending:
        out.append(pending)
    return out


def tok_is_word(t: str) -> bool:
    return not _NUM_RE.match(t)


def first_number(text: str, default=None):
    nums = find_numbers(text)
    return nums[0] if nums else default
