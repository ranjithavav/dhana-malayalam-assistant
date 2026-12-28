"""Calculator: '25 ഗുണം 4', 'pathu koottiyal anju', '100 minus 30', '50 divided by 5'."""
from dhana.speak import number_ml

# operator -> (words that mean it, how Dhana says it)
OPS = {
    "+": (["plus", "add", "koottiyal", "koottanam", "കൂട്ടണം", "കൂട്ടിയാൽ", "കൂട്ടുക", "കൂട്ടിയാല്", "പ്ലസ്", "+"], "കൂട്ടിയാൽ"),
    "-": (["minus", "kurachal", "kurakkanam", "കുറച്ചാൽ", "കുറയ്ക്കണം", "കുറയ്ക്കുക", "മൈനസ്", "-"], "കുറച്ചാൽ"),
    "*": (["into", "times", "x", "gunam", "gunichal", "ഗുണം", "ഗുണിച്ചാൽ", "ഗുണിക്കണം", "ഇൻറു", "ഇന്റു", "ടൈംസ്", "*", "×"], "ഗുണം"),
    "/": (["divided", "divide", "by", "harichal", "bhagam", "ഹരിച്ചാൽ", "ഹരിക്കണം", "ഭാഗം", "ഡിവൈഡ്", "/", "÷"], "ഹരിച്ചാൽ"),
}


def find_op(text):
    for tok in text.replace("+", " + ").replace("*", " * ").replace("/", " / ").replace("×", " × ").replace("÷", " ÷ ").split():
        for op, (words, _) in OPS.items():
            if tok in words:
                return op
    return None


def say_num(v):
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, float):
        v = round(v, 2)
    return number_ml(v)


def run(ctx):
    nums = ctx.slots.get("numbers", [])
    op = find_op(ctx.text)
    if len(nums) < 2 or not op:
        return {"say": "ഏത് കണക്കാണ്? ഉദാഹരണത്തിന്: ഇരുപത്തഞ്ച് ഗുണം നാല്."}
    a, b = nums[0], nums[1]
    if op == "/" and b == 0:
        return {"say": "പൂജ്യം കൊണ്ട് ഹരിക്കാൻ പറ്റില്ല."}
    result = {"+": a + b, "-": a - b, "*": a * b, "/": a / b}[op]
    return {"say": f"{say_num(a)} {OPS[op][1]} {say_num(b)}, ഉത്തരം {say_num(result)}."}
