"""Text clean-up before matching (Manglish -> Malayalam transliteration is in translit.py)."""
from __future__ import annotations

import re
import unicodedata

# Old-style chillu (consonant + virama + ZWJ) -> atomic chillu letters
_CHILLU = {
    "ണ്‍": "ൺ", "ന്‍": "ൻ", "ര്‍": "ർ", "ല്‍": "ൽ", "ള്‍": "ൾ", "ക്‍": "ൿ",
}
_PUNCT = re.compile(r"[^\w\s\u0D00-\u0D7F+*/×÷]", re.UNICODE)  # keeps calculator signs
_SPACE = re.compile(r"\s+")

# Wake / name words that carry no meaning for matching
_NAME_WORDS = {"dhana", "dhanaa", "dana", "ധന", "ധനാ", "ധനേ", "ധനെ", "hey", "hai", "ഹേ", "ഹെയ്", "ഹേയ്", "ഹെ", "ഹേധന", "ഹേതന", "ഹേയ്ധന", "ഹെയ്ധന", "heydhana"}


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    for old, new in _CHILLU.items():
        text = text.replace(old, new)
    text = text.replace("‌", "").replace("‍", "")
    text = text.lower()
    text = re.sub(r"(?<=\d),(?=\d)", "", text)          # 1,50,000 -> 150000 (digit-group commas)
    text = re.sub(r"(?<=\d)\.(?=\d)", "qqdotqq", text)  # keep decimal points (3.5) through the clean-up
    text = _PUNCT.sub(" ", text).replace("qqdotqq", ".")
    return _SPACE.sub(" ", text).strip()


def strip_name(text: str) -> str:
    """Remove 'hey dhana' style words. Keeps 'hi'/'hai' if it is the whole request."""
    words = text.split()
    kept = [w for w in words if w not in _NAME_WORDS]
    return " ".join(kept)
