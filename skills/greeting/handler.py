from datetime import datetime


def run(ctx):
    h = datetime.now().hour
    if 4 <= h < 12:
        greet = "സുപ്രഭാതം"
    elif 12 <= h < 16:
        greet = "നമസ്കാരം, ശുഭ ഉച്ച"
    elif 16 <= h < 20:
        greet = "നമസ്കാരം, ശുഭ സായാഹ്നം"
    else:
        greet = "നമസ്കാരം"
    return {"greet": greet}
