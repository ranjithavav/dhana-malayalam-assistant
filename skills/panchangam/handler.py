"""Malayalam panchangam: Kollavarsham date, naal (nakshatra), tithi, sunrise/sunset, Rahu kalam, Gulika, Yamagandam,
next pournami / amavasi / ekadashi. Computed offline for the place in config.yaml (panchangam:)."""
import datetime as dt
import re

from dhana.config import load_config
from dhana.panchangam import IST, MONTHS_ML, NAKSHATRAS, PAKSHA, Panchangam, Place, tithi_name
from dhana.speak import date_ml, number_ml, time_ml, weekday_ml

_cfg = load_config().get("panchangam", {})
P = Panchangam(Place(_cfg.get("place", "Thrissur"), float(_cfg.get("lat", 10.5276)), float(_cfg.get("lon", 76.2144))))

WANT = {  # what the question asks about: Malayalam stems, Manglish / English words
    "rahu": (["രാഹു", "ഗുളിക", "യമഗണ്ഡ", "യമകണ്ട", "എമകണ്ട"], ["rahu", "raahu", "rahukalam", "gulika", "guligan", "yamagandam", "yamakandam"]),
    "naal": (["നാൾ", "നക്ഷത്ര", "നാള്"], ["naal", "nal", "nakshatram", "nakshathram", "nakshatra", "star"]),
    "tithi": (["തിഥി", "തിധി", "പക്ഷം"], ["thithi", "tithi", "thidhi", "paksham"]),
    "mdate": (["മലയാള", "കൊല്ലവർഷ", "മാസം"], ["malayalam", "kollavarsham", "masam", "maasam"]),
    "sun": (["ഉദയ", "അസ്തമയ", "അസ്തമന", "സൂര്യ"], ["sunrise", "sunset", "udayam", "asthamayam", "suryodayam"]),
    "full": (["പൗർണ്ണമി", "പൗർണമി", "പൌർണമി", "വെളുത്തവാവ്", "വെളുത്ത വാവ്"], ["pournami", "pournami", "paurnami", "fullmoon", "full"]),
    "new": (["അമാവാസി", "കറുത്തവാവ്", "കറുത്ത വാവ്", "വാവ്"], ["amavasi", "amavasya", "vavu", "newmoon"]),
    "ekadashi": (["ഏകാദശി"], ["ekadashi", "ekadasi"]),
}
DAY_OFFSET = (([" നാളെ", "നാളത്തെ"], ["naale", "nale", "naalathe", "tomorrow"], 1),
              (["ഇന്നലെ", "ഇന്നലത്തെ"], ["innale", "innalathe", "yesterday"], -1))


def _has(text, words, stems, latin):
    return any(s in text for s in stems) or any(w in words for w in latin)


def t(x: dt.datetime) -> str:
    return time_ml(x.hour, x.minute)


def run(ctx):
    text = " " + ctx.text.lower() + " "
    words = set(re.findall(r"[a-z]+", text))
    offset, day_word = 0, "ഇന്ന്"
    for stems, latin, off in DAY_OFFSET:
        if _has(text, words, stems, latin):
            offset, day_word = off, ("നാളെ" if off == 1 else "ഇന്നലെ")
    now = dt.datetime.now(IST)
    d = now.date() + dt.timedelta(days=offset)
    want = [k for k, (stems, latin) in WANT.items() if _has(text, words, stems, latin)]
    if "full" in want and "new" in want:
        want.remove("new")

    if "full" in want or "new" in want:
        full = "full" in want
        at = P.next_moon_phase(now, full)
        name = "പൗർണ്ണമി (വെളുത്ത വാവ്)" if full else "അമാവാസി (കറുത്ത വാവ്)"
        when = "ഇന്ന്" if at.date() == now.date() else ("നാളെ" if at.date() == now.date() + dt.timedelta(days=1)
                                                          else f"{date_ml(at.date())}, {weekday_ml(at.date())}")
        return {"say": f"അടുത്ത {name} {when}. കൃത്യം സമയം {t(at)}."}
    if "ekadashi" in want:
        ed, ti = P.next_ekadashi(now.date() - dt.timedelta(days=1))
        when = "ഇന്ന്" if ed == now.date() else ("നാളെ" if ed == now.date() + dt.timedelta(days=1)
                                                   else f"{date_ml(ed)}, {weekday_ml(ed)}")
        return {"say": f"അടുത്ത ഏകാദശി {when} ആണ് — {PAKSHA[0 if ti < 15 else 1]}."}

    x = P.day(d)
    is_ = "ആണ്" if offset >= 0 else "ആയിരുന്നു"
    naal = NAKSHATRAS[x["naal"]]
    sun_naal = NAKSHATRAS[x["nakshatra_sunrise"]]
    if x["naal_next"] is not None:
        naal_txt = f"{naal} നാൾ, {t(x['nakshatra_end'])} വരെ; പിന്നെ {NAKSHATRAS[x['naal_next']]}"
    else:
        naal_txt = f"{naal} നാൾ ({sun_naal} {t(x['nakshatra_end'])} വരെ മാത്രം)"
    tithi_txt = f"{PAKSHA[x['paksha']]} {tithi_name(x['tithi'])}, {t(x['tithi_end'])} വരെ"
    mdate = f"കൊല്ലവർഷം {number_ml(x['me_year'])} {MONTHS_ML[x['me_month']]} {number_ml(x['me_day'])}"
    rahu = f"രാഹുകാലം {t(x['rahu'][0])} മുതൽ {t(x['rahu'][1])} വരെ"
    parts = []
    if "mdate" in want:
        parts.append(f"{day_word} {mdate} {is_}, {weekday_ml(d)}.")
    if "naal" in want:
        parts.append(f"{day_word} {naal_txt}.")
    if "tithi" in want:
        parts.append(f"{day_word} തിഥി {tithi_txt}.")
    if "rahu" in want:
        parts.append(f"{day_word} {rahu}. ഗുളികകാലം {t(x['gulika'][0])} മുതൽ, യമഗണ്ഡം {t(x['yama'][0])} മുതൽ.")
    if "sun" in want:
        parts.append(f"സൂര്യോദയം {t(x['sunrise'])}, അസ്തമയം {t(x['sunset'])}.")
    if not parts:  # the whole panchangam
        parts = [f"{day_word} {mdate}, {weekday_ml(d)}.", f"{naal_txt}.", f"തിഥി {tithi_txt}.",
                 f"{rahu}.", f"സൂര്യോദയം {t(x['sunrise'])}, അസ്തമയം {t(x['sunset'])}."]
    return {"say": " ".join(parts)}
