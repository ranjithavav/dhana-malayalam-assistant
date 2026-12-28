"""Malayalam panchangam, computed offline (PyEphem sun/moon positions, Lahiri ayanamsa, Kerala conventions).

Times are Indian Standard Time for the configured place (default Thrissur).
  Kollavarsham month starts on the day of sankranti if it happens before 3/5 of daytime, else the next day.
  The day's naal (nakshatra) is the one at sunrise, unless it ends within 6 nazhika (2 h 24 min) after sunrise.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass

import ephem

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

MONTHS_ML = ["മേടം", "ഇടവം", "മിഥുനം", "കർക്കടകം", "ചിങ്ങം", "കന്നി", "തുലാം", "വൃശ്ചികം", "ധനു", "മകരം", "കുംഭം", "മീനം"]
NAKSHATRAS = ["അശ്വതി", "ഭരണി", "കാർത്തിക", "രോഹിണി", "മകയിരം", "തിരുവാതിര", "പുണർതം", "പൂയം", "ആയില്യം",
              "മകം", "പൂരം", "ഉത്രം", "അത്തം", "ചിത്തിര", "ചോതി", "വിശാഖം", "അനിഴം", "തൃക്കേട്ട",
              "മൂലം", "പൂരാടം", "ഉത്രാടം", "തിരുവോണം", "അവിട്ടം", "ചതയം", "പൂരുരുട്ടാതി", "ഉത്രട്ടാതി", "രേവതി"]
TITHIS = ["പ്രഥമ", "ദ്വിതീയ", "തൃതീയ", "ചതുർത്ഥി", "പഞ്ചമി", "ഷഷ്ഠി", "സപ്തമി", "അഷ്ടമി", "നവമി", "ദശമി",
          "ഏകാദശി", "ദ്വാദശി", "ത്രയോദശി", "ചതുർദശി"]
PAKSHA = ["വെളുത്ത പക്ഷം", "കറുത്ത പക്ഷം"]  # shukla, krishna
# eighth of daytime (1-based), Monday..Sunday
RAHU = [2, 7, 5, 6, 4, 3, 8]
YAMA = [4, 3, 2, 1, 7, 6, 5]
GULIKA = [6, 5, 4, 3, 2, 1, 7]


def tithi_name(i: int) -> str:
    """i = 0..29 (0 = shukla prathama, 14 = pournami, 29 = amavasi)"""
    if i == 14:
        return "പൗർണ്ണമി"
    if i == 29:
        return "അമാവാസി"
    return TITHIS[i % 15]


def _edate(t: dt.datetime) -> ephem.Date:
    return ephem.Date(t.astimezone(dt.timezone.utc).replace(tzinfo=None))


def _pydt(d) -> dt.datetime:
    return ephem.Date(d).datetime().replace(tzinfo=dt.timezone.utc).astimezone(IST)


def ayanamsa(t: dt.datetime) -> float:
    """Lahiri (Chitrapaksha) ayanamsa in degrees."""
    years = (ephem.julian_date(_edate(t)) - 2451545.0) / 365.25
    return 23.857092 + years * 50.2788 / 3600.0


def _lons(t: dt.datetime) -> tuple[float, float]:
    """Apparent tropical ecliptic longitudes (sun, moon) in degrees, equinox of date."""
    d = _edate(t)
    sun, moon = ephem.Sun(), ephem.Moon()
    sun.compute(d, epoch=d)
    moon.compute(d, epoch=d)
    return (math.degrees(ephem.Ecliptic(sun, epoch=d).lon) % 360,
            math.degrees(ephem.Ecliptic(moon, epoch=d).lon) % 360)


def elongation(t) -> float:
    s, m = _lons(t)
    return (m - s) % 360


def moon_sidereal(t) -> float:
    return (_lons(t)[1] - ayanamsa(t)) % 360


def sun_sidereal(t) -> float:
    return (_lons(t)[0] - ayanamsa(t)) % 360


def _crossing(f, target: float, t0: dt.datetime, t1: dt.datetime) -> dt.datetime:
    """First time in [t0, t1] where the increasing angle f(t) passes target (mod 360). Bisection to ~10 s."""
    g = lambda t: ((f(t) - target + 180) % 360) - 180
    a, b = t0, t1
    if g(a) >= 0:
        return a
    for _ in range(40):
        mid = a + (b - a) / 2
        if g(mid) < 0:
            a = mid
        else:
            b = mid
        if (b - a).total_seconds() < 10:
            break
    return b


@dataclass
class Place:
    name: str = "Thrissur"
    lat: float = 10.5276
    lon: float = 76.2144


class Panchangam:
    def __init__(self, place: Place | None = None) -> None:
        self.place = place or Place()

    def _observer(self, d: dt.date) -> ephem.Observer:
        o = ephem.Observer()
        o.lat, o.lon = str(self.place.lat), str(self.place.lon)
        o.elevation = 0
        o.date = _edate(dt.datetime(d.year, d.month, d.day, 0, 0, tzinfo=IST))
        return o

    def sun_times(self, d: dt.date) -> tuple[dt.datetime, dt.datetime]:
        o = self._observer(d)
        rise = o.next_rising(ephem.Sun())
        sett = o.next_setting(ephem.Sun())
        return _pydt(rise), _pydt(sett)

    # ---------- elements ----------
    def tithi_at(self, t: dt.datetime) -> tuple[int, dt.datetime]:
        i = int(elongation(t) // 12)
        return i, _crossing(elongation, ((i + 1) * 12) % 360, t, t + dt.timedelta(days=1.6))

    def nakshatra_at(self, t: dt.datetime) -> tuple[int, dt.datetime]:
        span = 360 / 27
        i = int(moon_sidereal(t) // span)
        return i, _crossing(moon_sidereal, ((i + 1) * span) % 360, t, t + dt.timedelta(days=1.4))

    def malayalam_date(self, d: dt.date) -> tuple[int, int, int]:
        """(kollavarsham year, month index 0=Medam, day)"""
        noon = dt.datetime(d.year, d.month, d.day, 12, tzinfo=IST)
        for back in (0, 1):
            sid = sun_sidereal(noon)
            # most recent sankranti before the end of day d (or of the month before, on the second pass)
            sign = int(sid // 30) - back
            day_end = dt.datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=IST)
            approx = day_end - dt.timedelta(days=(sun_sidereal(day_end) - sign * 30) % 360 / 0.9856 + 2)
            sank = _crossing(sun_sidereal, (sign * 30) % 360, approx, day_end)
            if sank >= day_end:  # crossing not yet happened by the end of today
                continue
            sd = sank.date()
            rise, sett = self.sun_times(sd)
            first = sd if sank <= rise + (sett - rise) * 0.6 else sd + dt.timedelta(days=1)
            if first <= d:
                m = sign % 12
                year = (d.year if (m >= 4 and d.month >= 8) else d.year - 1) - 824
                return year, m, (d - first).days + 1
        raise RuntimeError("could not find month start")

    def day(self, d: dt.date) -> dict:
        rise, sett = self.sun_times(d)
        ti, t_end = self.tithi_at(rise)
        ni, n_end = self.nakshatra_at(rise)
        naal, naal_next = ni, None
        if n_end < rise + dt.timedelta(hours=2, minutes=24):  # Kerala: needs 6 nazhika after sunrise
            naal = (ni + 1) % 27
        else:
            naal_next = (ni + 1) % 27
        year, month, mday = self.malayalam_date(d)
        part = (sett - rise) / 8
        wd = d.weekday()
        slot = lambda k: (rise + part * (k - 1), rise + part * k)
        return {"date": d, "weekday": wd, "sunrise": rise, "sunset": sett,
                "tithi": ti, "tithi_end": t_end, "paksha": 0 if ti < 15 else 1,
                "nakshatra_sunrise": ni, "nakshatra_end": n_end, "naal": naal, "naal_next": naal_next,
                "me_year": year, "me_month": month, "me_day": mday,
                "rahu": slot(RAHU[wd]), "yama": slot(YAMA[wd]), "gulika": slot(GULIKA[wd])}

    # ---------- coming events ----------
    def next_moon_phase(self, after: dt.datetime, full: bool) -> dt.datetime:
        f = ephem.next_full_moon if full else ephem.next_new_moon
        return _pydt(f(_edate(after)))

    def next_ekadashi(self, after: dt.date) -> tuple[dt.date, int]:
        """Next day whose sunrise tithi is ekadashi (shukla 10 or krishna 25). Returns (date, tithi index)."""
        d = after
        for _ in range(20):
            d += dt.timedelta(days=1)
            ti, _ = self.tithi_at(self.sun_times(d)[0])
            if ti in (10, 25):
                return d, ti
        raise RuntimeError("ekadashi not found")
