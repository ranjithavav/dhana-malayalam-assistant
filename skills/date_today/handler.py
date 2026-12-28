from datetime import date

from dhana.speak import date_ml, number_ml, weekday_ml


def run(ctx):
    today = date.today()
    return {"date": date_ml(today), "weekday": weekday_ml(today), "year": number_ml(today.year)}
