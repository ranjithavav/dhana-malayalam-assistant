"""Reminder: 'പത്ത് മിനിറ്റ് കഴിഞ്ഞ് ചായ കുടിക്കാൻ ഓർമ്മിപ്പിക്കൂ', 'remind me in 5 minutes'.

The reminder is spoken in the same browser that asked, when it is due (that page must be open).
"""
from dhana.nlu.numbers import word_value
from dhana.speak import duration_ml

UNITS = [
    (3600, ["മണിക്കൂർ", "മണിക്കൂറ്", "manikkoor", "manikoor", "hour", "hours", "hr"]),
    (1, ["സെക്കൻഡ്", "സെക്കന്റ്", "second", "seconds", "sec"]),
    (60, ["മിനിറ്റ്", "മിനുട്ട്", "മിനിട്ട്", "minute", "minutes", "min", "minit"]),
]
FILLER = {"കഴിഞ്ഞ്", "കഴിഞ്ഞു", "ശേഷം", "ഓർമ്മിപ്പിക്കൂ", "ഓർമ്മിപ്പിക്കണം", "ഓർമ്മപ്പെടുത്തൂ", "ഓർമ്മിപ്പിക്കുക",
          "എന്നെ", "ഒന്ന്", "remind", "me", "in", "after", "to", "reminder", "kazhinju", "ormippikku",
          "ormippikkanam", "shesham", "എന്ന്", "ഒരു", "oru"}


def run(ctx):
    words = ctx.text.split()
    unit = 60
    for secs, names in UNITS:
        if any(w in names for w in words):
            unit = secs
            break
    nums = ctx.slots.get("numbers", [])
    amount = nums[0] if nums else (1 if any(w in ("ഒരു", "oru", "an", "a") for w in words) else None)
    if not amount:
        return {"say": "എത്ര സമയം കഴിഞ്ഞ് ഓർമ്മിപ്പിക്കണം? ഉദാഹരണത്തിന്: പത്ത് മിനിറ്റ് കഴിഞ്ഞ് ഓർമ്മിപ്പിക്കൂ."}
    seconds = int(amount * unit)
    unit_words = {n for _, names in UNITS for n in names}
    task = " ".join(w for w in words if w not in FILLER and w not in unit_words and word_value(w) is None
                    and not w.endswith("ത്തി")).strip()
    text = f"ഓർമ്മപ്പെടുത്തൽ: {task}, സമയമായി." if task else "ഓർമ്മപ്പെടുത്തൽ: നിങ്ങൾ പറഞ്ഞ സമയം ആയി."
    return {"say": f"ശരി, {duration_ml(seconds)} കഴിഞ്ഞ് ഓർമ്മിപ്പിക്കാം.",
            "_remind": {"in_seconds": seconds, "text": text}}
