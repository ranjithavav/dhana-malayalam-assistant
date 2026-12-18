from datetime import datetime

from dhana.speak import time_ml


def run(ctx):
    now = datetime.now()
    return {"time": time_ml(now.hour, now.minute)}
