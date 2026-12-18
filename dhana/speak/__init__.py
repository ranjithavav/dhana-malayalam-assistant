"""Turn numbers, times and dates into spoken Malayalam words.

Used by skills so the TTS reads "പത്തര മണി" instead of "10:30".
"""
from __future__ import annotations

import datetime as _dt

_ONES = ["പൂജ്യം", "ഒന്ന്", "രണ്ട്", "മൂന്ന്", "നാല്", "അഞ്ച്", "ആറ്", "ഏഴ്", "എട്ട്", "ഒമ്പത്",
         "പത്ത്", "പതിനൊന്ന്", "പന്ത്രണ്ട്", "പതിമൂന്ന്", "പതിനാല്", "പതിനഞ്ച്", "പതിനാറ്",
         "പതിനേഴ്", "പതിനെട്ട്", "പത്തൊമ്പത്"]
_TENS = {20: "ഇരുപത്", 30: "മുപ്പത്", 40: "നാല്പത്", 50: "അമ്പത്", 60: "അറുപത്",
         70: "എഴുപത്", 80: "എൺപത്", 90: "തൊണ്ണൂറ്"}
# stem used when a unit follows: ഇരുപത് -> ഇരുപത്ത(ഞ്ച്)
_TENS_STEM = {k: v[:-1] + "്ത" for k, v in _TENS.items() if k != 90}
_TENS_STEM[90] = "തൊണ്ണൂറ്റ"
# what is appended to a tens stem for each unit 1..9
_UNIT_SUFFIX = {1: "ൊന്ന്", 2: "ിരണ്ട്", 3: "ിമൂന്ന്", 4: "ിനാല്", 5: "ഞ്ച്",
                6: "ാറ്", 7: "േഴ്", 8: "െട്ട്", 9: "ൊമ്പത്"}
_HUNDREDS = {1: "നൂറ്", 2: "ഇരുനൂറ്", 3: "മുന്നൂറ്", 4: "നാനൂറ്", 5: "അഞ്ഞൂറ്",
             6: "അറുനൂറ്", 7: "എഴുനൂറ്", 8: "എണ്ണൂറ്", 9: "തൊള്ളായിരം"}
_THOUSANDS = {1: "ആയിരം", 2: "രണ്ടായിരം", 3: "മൂവായിരം", 4: "നാലായിരം", 5: "അയ്യായിരം",
              6: "ആറായിരം", 7: "ഏഴായിരം", 8: "എണ്ണായിരം", 9: "ഒമ്പതിനായിരം", 10: "പതിനായിരം"}


def _join_form(word: str) -> str:
    """Form of a round number used when more follows: നൂറ് -> നൂറ്റി, ആയിരം -> ആയിരത്തി."""
    if word.endswith("ം"):
        return word[:-1] + "ത്തി"
    if word.endswith("റ്"):
        return word[:-2] + "റ്റി"
    if word.endswith("്"):
        return word[:-1] + "ി"
    return word


def _below_100(n: int) -> str:
    if n < 20:
        return _ONES[n]
    tens, unit = divmod(n, 10)
    if unit == 0:
        return _TENS[tens * 10]
    return _TENS_STEM[tens * 10] + _UNIT_SUFFIX[unit]


def number_ml(n: int | float) -> str:
    """Whole numbers in Malayalam words (negative and decimals supported)."""
    if isinstance(n, float) and not n.is_integer():
        whole, frac = f"{n:.2f}".rstrip("0").split(".")
        digits = " ".join(_ONES[int(d)] for d in frac)
        return f"{number_ml(int(whole))} പോയിന്റ് {digits}"
    n = int(n)
    if n < 0:
        return "മൈനസ് " + number_ml(-n)
    if n < 100:
        return _below_100(n)

    parts: list[str] = []
    for size, name in ((10_000_000, "കോടി"), (100_000, "ലക്ഷം")):
        if n >= size:
            q, n = divmod(n, size)
            parts.append(name if q == 1 else f"{number_ml(q)} {name}")
    if n >= 1000:
        q, n = divmod(n, 1000)
        if q in _THOUSANDS:
            parts.append(_THOUSANDS[q])
        else:
            w = number_ml(q)
            parts.append(w[:-1] + "ായിരം" if w.endswith("്") else f"{w} ആയിരം")
    if n >= 100:
        q, n = divmod(n, 100)
        parts.append(_HUNDREDS[q])
    if n:
        parts.append(_below_100(n))
    # every round part except the last takes its joining form
    return " ".join([_join_form(p) for p in parts[:-1]] + parts[-1:])


def money_ml(amount: int | float) -> str:
    rupees = int(amount)
    paise = round((float(amount) - rupees) * 100)
    text = f"{number_ml(rupees)} രൂപ"
    if paise:
        text += f" {number_ml(paise)} പൈസ"
    return text


def _stem(hour_word: str) -> str:
    return hour_word[:-1] if hour_word.endswith("്") else hour_word


def day_period_ml(hour: int) -> str:
    if hour < 4:
        return "രാത്രി"
    if hour < 6:
        return "പുലർച്ചെ"
    if hour < 12:
        return "രാവിലെ"
    if hour < 15:
        return "ഉച്ചയ്ക്ക്"
    if hour < 19:
        return "വൈകുന്നേരം"
    return "രാത്രി"


def time_ml(hour: int, minute: int, with_period: bool = True) -> str:
    """10:30 -> 'രാവിലെ പത്തര മണി', 16:15 -> 'വൈകുന്നേരം നാലേകാൽ', 9:07 -> 'ഒമ്പത് മണി ഏഴ് മിനിറ്റ്'."""
    h12 = hour % 12 or 12
    word = _ONES[h12]
    if minute == 0:
        spoken = f"{word} മണി"
    elif minute == 15:
        spoken = f"{_stem(word)}േകാൽ"
    elif minute == 30:
        spoken = f"{_stem(word)}ര മണി"
    elif minute == 45:
        spoken = f"{_stem(word)}േമുക്കാൽ"
    else:
        spoken = f"{word} മണി {number_ml(minute)} മിനിറ്റ്"
    return f"{day_period_ml(hour)} {spoken}" if with_period else spoken


MONTHS = ["ജനുവരി", "ഫെബ്രുവരി", "മാർച്ച്", "ഏപ്രിൽ", "മെയ്", "ജൂൺ", "ജൂലൈ",
          "ഓഗസ്റ്റ്", "സെപ്റ്റംബർ", "ഒക്ടോബർ", "നവംബർ", "ഡിസംബർ"]
WEEKDAYS = ["തിങ്കളാഴ്ച", "ചൊവ്വാഴ്ച", "ബുധനാഴ്ച", "വ്യാഴാഴ്ച", "വെള്ളിയാഴ്ച", "ശനിയാഴ്ച", "ഞായറാഴ്ച"]


def date_ml(d: _dt.date, with_year: bool = False, with_weekday: bool = False) -> str:
    """date(2026,12,17) -> 'ഡിസംബർ പതിനേഴ്' (optionally with year / weekday)."""
    text = f"{MONTHS[d.month - 1]} {number_ml(d.day)}"
    if with_year:
        text = f"{number_ml(d.year)} {text}"
    if with_weekday:
        text = f"{text}, {WEEKDAYS[d.weekday()]}"
    return text


def weekday_ml(d: _dt.date) -> str:
    return WEEKDAYS[d.weekday()]


def duration_ml(seconds: int) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{number_ml(h)} മണിക്കൂർ")
    if m:
        parts.append(f"{number_ml(m)} മിനിറ്റ്")
    if s or not parts:
        parts.append(f"{number_ml(s)} സെക്കൻഡ്")
    return " ".join(parts)
