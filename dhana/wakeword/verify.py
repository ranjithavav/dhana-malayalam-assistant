"""Second check for the wake word: speech recognition must hear Dhana's name.

The on-device detector wakes on a lower score (it hears more real voices), then the server transcribes the
last ~1.5 s and accepts only if the name is there. On practice clips this accepted 58/60 "ഹേ ധന" and
rejected near-misses such as ധനം, ധനമന്ത്രി, ധന്യ, വേദന, തന്ന, "ഹേ നന്ദന".
"""
from __future__ import annotations

import re

# "ധന" / "ദന" / "ധനാ" / "തന" as a word of its own, or glued to "hey" ("ഹേദന"); Latin spellings too
NAME = re.compile(r"(?:^|[\s,.!?]|ഹേ|ഹെ|ഹേയ്|ഹെയ്|ഹൈ|ഹായ്)(?:ധ|ദ|ദ്ധ|ത)(?:ന|ാന)ാ?(?=$|[\s,.!?])"
                  r"|\b(?:hey\s*)?d?h?ana\b", re.IGNORECASE)

# detector scores that ask for the second check, per sensitivity (the calibrated thresholds still wake at once)
CANDIDATE = {"high": 0.25, "normal": 0.45, "low": 0.75}


def heard_name(text: str) -> bool:
    return bool(NAME.search(text or ""))
