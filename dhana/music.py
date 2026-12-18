"""Music library: music/<category>/... audio files, played in the browser that asked.

Every sub-folder of the music folder is a category (romantic, devotional, children, or any name you like).
Files in deeper folders belong to the top folder's category. Files directly in music/ are only in "all songs".
"""
from __future__ import annotations

import random
import re
import unicodedata
from pathlib import Path
from urllib.parse import quote

from rapidfuzz import fuzz

ROOT = Path(__file__).resolve().parent.parent
AUDIO = {".mp3", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".wav", ".flac", ".webm"}
MAX_TRACKS = 300

# folder name -> (spoken Malayalam name, words people use for it)
KNOWN = {
    "romantic": ("പ്രണയ ഗാനങ്ങൾ", ["romantic", "romance", "love", "pranayam", "pranaya", "premam", "പ്രണയ", "റൊമാന്റിക്", "പ്രേമ", "ലവ്"]),
    "devotional": ("ഭക്തിഗാനങ്ങൾ", ["devotional", "bhakthi", "bhakti", "bhakthiganam", "bhakthiganangal", "keerthanam", "ഭക്തി", "കീർത്തന", "ഡിവോഷണൽ"]),
    "children": ("കുട്ടികളുടെ പാട്ടുകൾ", ["children", "child", "kids", "kid", "kutti", "kuttikal", "kuttikalude", "nursery", "rhymes", "കുട്ടി", "കുഞ്ഞ", "നഴ്സറി"]),
    "sad": ("ശോക ഗാനങ്ങൾ", ["sad", "dukham", "shokam", "ദുഃഖ", "ദുഖ", "ശോക", "സങ്കട"]),
    "melody": ("മെലഡി പാട്ടുകൾ", ["melody", "melodies", "മെലഡി"]),
    "old": ("പഴയ പാട്ടുകൾ", ["old", "pazhaya", "classic", "evergreen", "പഴയ", "ഓൾഡ്"]),
    "film": ("സിനിമാ ഗാനങ്ങൾ", ["film", "cinema", "movie", "സിനിമ", "ഫിലിം"]),
    "folk": ("നാടൻ പാട്ടുകൾ", ["folk", "nadan", "naadan", "നാടൻ"]),
    "classical": ("ശാസ്ത്രീയ സംഗീതം", ["classical", "carnatic", "sasthreeya", "ശാസ്ത്രീയ", "കർണാടക", "ക്ലാസിക്കൽ"]),
    "dance": ("അടിപൊളി പാട്ടുകൾ", ["dance", "fast", "adipoli", "party", "അടിപൊളി", "ഡാൻസ്", "തട്ടുപൊളിപ്പൻ"]),
}

# words that are part of the command, not of a song or category name
COMMAND_WORDS = set("""
play paattu pattu paatu pattukal paattukal paatukal song songs music sangeetham vekku veykku vaykku idu idoo kelkkanam
kelpikku onnu oru ente enikku the a some put on please plz pls kelkkam venam vende ittu thaa tharu
പാട്ട് പാട്ടുകൾ പാട്ടു ഗാനം ഗാനങ്ങൾ സംഗീതം മ്യൂസിക് വെക്കൂ വയ്ക്കൂ വെക്കു വെയ്ക്കൂ ഇടൂ ഇട് കേൾക്കണം കേൾപ്പിക്കൂ ഒന്ന് ഒരു
എനിക്ക് പ്ലേ ചെയ്യൂ ചെയ്യു ചെയ്യ് വേണം തരൂ
""".split())


def music_root(cfg: dict | None = None) -> Path:
    folder = Path(str(((cfg or {}).get("music") or {}).get("folder") or "music"))
    return (folder if folder.is_absolute() else ROOT / folder).resolve()


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFC", s).lower()
    s = re.sub(r"[_\-.()\[\]]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def spoken_name(cat: str) -> str:
    known = KNOWN.get(cat.lower())
    return known[0] if known else f"{cat} പാട്ടുകൾ"


class Library:
    def __init__(self, root: Path) -> None:
        self.root = root

    def categories(self) -> dict[str, list[Path]]:
        """{folder name: [files]} for every top-level folder that has audio (empty folders included as [])."""
        out: dict[str, list[Path]] = {}
        if not self.root.is_dir():
            return out
        for d in sorted(self.root.iterdir()):
            if d.is_dir() and not d.name.startswith("."):
                out[d.name] = sorted(p for p in d.rglob("*") if p.is_file() and p.suffix.lower() in AUDIO)
        return out

    def all_files(self) -> list[Path]:
        if not self.root.is_dir():
            return []
        return sorted(p for p in self.root.rglob("*") if p.is_file() and p.suffix.lower() in AUDIO)

    def find_category(self, text: str, cats) -> str | None:
        t = " " + _norm(text) + " "
        words = set(t.split())
        for cat in cats:  # the folder's own name first (works for any name, Malayalam too)
            n = _norm(cat)
            if n and (n in words or (len(n) > 3 and f" {n}" in t)):
                return cat
        for cat in cats:
            known = KNOWN.get(cat.lower())
            if known and any((w in words) if w.isascii() else (w in t) for w in known[1]):
                return cat
        return None

    def wanted_missing_category(self, text: str) -> str | None:
        """A known category the user asked for that has no folder yet."""
        t = " " + _norm(text) + " "
        words = set(t.split())
        for cat, (_, keys) in KNOWN.items():
            if any((w in words) if w.isascii() else (w in t) for w in keys):
                return cat
        return None

    def find_songs(self, text: str, files: list[Path]) -> list[Path]:
        """Songs whose file name matches the words left after removing command words."""
        rest = " ".join(w for w in _norm(text).split() if w not in COMMAND_WORDS)
        if len(rest) < 3:
            return []
        scored = []
        for p in files:
            title = _norm(p.stem)
            s = max(fuzz.partial_ratio(rest, title), fuzz.token_set_ratio(rest, title))
            if s >= 85:
                scored.append((s, p))
        scored.sort(key=lambda x: -x[0])
        return [p for _, p in scored]

    def track(self, p: Path) -> dict:
        rel = p.relative_to(self.root).as_posix()
        return {"title": p.stem.replace("_", " "), "url": "/api/music/" + quote(rel),
                "category": rel.split("/")[0] if "/" in rel else ""}

    def playlist(self, files: list[Path], shuffle: bool = True, first: Path | None = None) -> list[dict]:
        files = list(files)
        if shuffle:
            random.shuffle(files)
        if first is not None:
            files = [first] + [f for f in files if f != first]
        return [self.track(p) for p in files[:MAX_TRACKS]]

    def resolve(self, rel: str) -> Path | None:
        """Safe path for /api/music/<rel>: must be an audio file inside the music folder."""
        try:
            p = (self.root / rel).resolve()
        except (OSError, ValueError):
            return None
        if self.root not in p.parents or p.suffix.lower() not in AUDIO or not p.is_file():
            return None
        return p
