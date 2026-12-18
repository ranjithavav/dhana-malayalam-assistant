"""Plays songs from the music folder (music/romantic, music/devotional, music/children, ... any folder name)
in the browser that asked. Also: stop, pause, continue, next, previous, louder/softer, list the folders."""
import re

from dhana.config import load_config
from dhana.music import KNOWN, Library, music_root, spoken_name
from dhana.speak import number_ml

LIB = Library(music_root(load_config()))

INTENTS = [  # (action, Malayalam stems, Latin words) — first match wins
    ("list", ["ഏതൊക്കെ", "ഏതെല്ലാം", "എന്തൊക്കെ"], ["ethokke", "ethellam", "enthokke", "which", "list"]),
    ("pause", ["പോസ്", "നിർത്തിവ", "ഒന്ന് നിർത്ത"], ["pause"]),
    ("stop", ["നിർത്ത", "നിറുത്ത", "മതി", "ഓഫ്", "സ്റ്റോപ്പ്"], ["stop", "nirthu", "nirthoo", "nirthy", "niruthu", "mathi", "off"]),
    ("resume", ["തുടര", "വീണ്ടും വെ", "റെസ്യൂം"], ["continue", "resume", "thudaru", "thudarooo", "thudaroo", "veendum"]),
    ("next", ["അടുത്ത", "വേറെ", "മറ്റൊരു", "നെക്സ്റ്റ്", "സ്കിപ്പ്"], ["next", "adutha", "vere", "skip", "mattoru"]),
    ("previous", ["മുമ്പത്തെ", "മുൻപത്തെ", "പഴയത്", "തിരിച്ച്"], ["previous", "prev", "back", "munpathe", "mumbathe"]),
    ("louder", ["കൂട്ട", "ഉറക്കെ"], ["louder", "koottu", "kootu", "up", "increase", "urakke"]),
    ("softer", ["കുറയ്ക്ക", "കുറക്ക", "പതുക്കെ"], ["softer", "kurakku", "kuraykku", "down", "decrease", "pathukke", "low"]),
]
SAY = {"stop": "ശരി, പാട്ട് നിർത്തി.", "pause": "ശരി, പാട്ട് ഒന്ന് നിർത്തി വെക്കുന്നു.", "resume": "ശരി, തുടരുന്നു.",
       "next": "അടുത്ത പാട്ട്.", "previous": "മുമ്പത്തെ പാട്ട്.", "louder": "ശബ്ദം കൂട്ടി.", "softer": "ശബ്ദം കുറച്ചു."}
SONG_WORDS = ["പാട്ട", "ഗാന", "സംഗീത", "മ്യൂസിക്", "song", "paatt", "patt", "paat", "music", "sangeeth"]


def _intent(text):
    words = set(re.findall(r"[a-z]+", text))
    for action, stems, latin in INTENTS:
        if any(s in text for s in stems) or any(w in words for w in latin):
            if action in ("louder", "softer") and not any(k in text for k in ["ശബ്ദ", "വോള്യ", "sound", "volume", "shabd", "saund"]):
                continue  # "koottu" alone is not about the volume
            return action
    return "play"


def run(ctx):
    text = ctx.text.lower()
    action = _intent(text)
    cats = LIB.categories()
    if action == "list":
        full = [c for c, files in cats.items() if files]
        if not full:
            return {"say": "സംഗീത ഫോൾഡറിൽ ഇപ്പോൾ പാട്ടുകൾ ഒന്നുമില്ല."}
        return {"say": "എന്റെ കയ്യിൽ " + ", ".join(spoken_name(c) for c in full) + " ഉണ്ട്. ഏത് വെക്കണം?"}
    if action in ("next", "previous", "resume") and LIB.find_songs(text, LIB.all_files()):
        action = "play"  # a song title that happens to contain such a word
    if action != "play":
        return {"say": SAY[action], "_music": {"action": action}}

    cat = LIB.find_category(text, cats.keys())
    if cat:
        files = cats[cat]
        if not files:
            return {"say": f"{spoken_name(cat)} ഫോൾഡറിൽ പാട്ടുകൾ ഒന്നുമില്ല. music\\{cat} എന്ന ഫോൾഡറിൽ പാട്ടുകൾ ഇടൂ."}
        songs = LIB.find_songs(text, files)
        if songs:
            return _play(songs[0].stem, LIB.playlist(files, first=songs[0]))
        return _play(None, LIB.playlist(files), f"ശരി, {spoken_name(cat)} വെക്കുന്നു.")

    missing = LIB.wanted_missing_category(text)
    if missing:
        return {"say": f"{KNOWN[missing][0]} എന്റെ കയ്യിൽ ഇല്ല. music\\{missing} എന്ന ഫോൾഡർ ഉണ്ടാക്കി പാട്ടുകൾ ഇടൂ."}
    every = LIB.all_files()
    if not every:
        return {"say": "സംഗീത ഫോൾഡറിൽ ഇപ്പോൾ പാട്ടുകൾ ഒന്നുമില്ല. Dhana-യുടെ music ഫോൾഡറിൽ പാട്ടുകൾ ഇടൂ."}
    songs = LIB.find_songs(text, every)
    if songs:
        return _play(songs[0].stem, LIB.playlist(every, first=songs[0]))
    if not any(w in text for w in SONG_WORDS):
        return {"say": "ഏത് പാട്ട് വെക്കണം? ഉദാഹരണം: പ്രണയ ഗാനങ്ങൾ വെക്കൂ."}
    return _play(None, LIB.playlist(every), f"ശരി, പാട്ടുകൾ വെക്കുന്നു. ആകെ {number_ml(len(every))} പാട്ടുകൾ.")


def _play(title, tracks, say=None):
    if title:
        say = "ശരി, " + title.replace("_", " ") + " വെക്കുന്നു."
    return {"say": say, "_music": {"action": "play", "tracks": tracks}}
