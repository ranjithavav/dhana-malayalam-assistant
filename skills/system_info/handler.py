"""Battery, disk and memory of the Dhana PC (Windows and Linux)."""
import ctypes
import os
import shutil
from pathlib import Path

from dhana.speak import number_ml

WINDOWS = os.name == "nt"
NO_BATTERY = "ഈ കമ്പ്യൂട്ടറിൽ ബാറ്ററി വിവരം ലഭ്യമല്ല."


class _Power(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
                ("BatteryLifePercent", ctypes.c_byte), ("SystemStatusFlag", ctypes.c_byte),
                ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]


class _Mem(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def _battery_state():
    """-> (percent, plugged in) or None when this PC has no battery."""
    if WINDOWS:
        p = _Power()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(p)) or p.BatteryLifePercent in (-1, 255):
            return None
        return p.BatteryLifePercent & 0xFF, p.ACLineStatus == 1
    base = Path("/sys/class/power_supply")
    bats = [d for d in base.glob("*") if (d / "type").exists() and (d / "type").read_text().strip() == "Battery"]
    if not bats or not (bats[0] / "capacity").exists():
        return None
    pct = int((bats[0] / "capacity").read_text().strip())
    status = (bats[0] / "status").read_text().strip() if (bats[0] / "status").exists() else ""
    ac = any((d / "online").read_text().strip() == "1" for d in base.glob("*")
             if (d / "type").exists() and (d / "type").read_text().strip() == "Mains" and (d / "online").exists())
    return pct, ac or status in ("Charging", "Full")


def battery():
    state = _battery_state()
    if state is None:
        return NO_BATTERY
    pct, plugged = state
    return f"ബാറ്ററി {number_ml(pct)} ശതമാനം ഉണ്ട്, {'ചാർജ് ചെയ്യുന്നുണ്ട്' if plugged else 'ചാർജറിൽ കുത്തിയിട്ടില്ല'}."


def disk():
    if WINDOWS:
        free = shutil.disk_usage("C:\\").free / 2**30
        return f"സി ഡ്രൈവിൽ {number_ml(round(free))} ജി ബി സ്ഥലം ബാക്കിയുണ്ട്."
    free = shutil.disk_usage("/").free / 2**30
    return f"ഡിസ്കിൽ {number_ml(round(free))} ജി ബി സ്ഥലം ബാക്കിയുണ്ട്."


def _memory_state():
    """-> (percent used, GB free)"""
    if WINDOWS:
        m = _Mem()
        m.dwLength = ctypes.sizeof(_Mem)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.dwMemoryLoad, m.ullAvailPhys / 2**30
    info = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        k, v = line.split(":", 1)
        info[k] = int(v.split()[0])  # kB
    total, avail = info["MemTotal"], info.get("MemAvailable", info.get("MemFree", 0))
    return round(100 * (total - avail) / total), avail / 2**20


def memory():
    used, free = _memory_state()
    return f"മെമ്മറി {number_ml(used)} ശതമാനം ഉപയോഗത്തിലാണ്, {number_ml(round(free))} ജി ബി ഫ്രീ ആണ്."


def run(ctx):
    t = ctx.text
    if any(w in t for w in ("ഡിസ്ക്", "disk", "സ്പേസ്", "space", "storage")):
        return {"say": disk()}
    if any(w in t for w in ("മെമ്മറി", "memory", "ram", "റാം")):
        return {"say": memory()}
    return {"say": battery()}
