"""Opens an app on the Dhana PC. Only apps in APPS can be opened, and only when asked from this PC
(not from phones or other computers on the network). Add your own apps to APPS.
On Linux the first program in the list that is installed is started."""
import os
import shutil
import subprocess

# id: (spoken name, words people use, Windows target, Linux programs to try in order)
APPS = {
    "notepad": ("നോട്ട്പാഡ്", ["notepad", "നോട്ട്പാഡ്", "നോട്ട്", "note"], "notepad.exe",
                ["gnome-text-editor", "gedit", "kate", "mousepad", "xed", "pluma"]),
    "calculator": ("കാൽക്കുലേറ്റർ", ["calculator", "calc", "കാൽക്കുലേറ്റർ", "കാൽകുലേറ്റർ"], "calc.exe",
                   ["gnome-calculator", "kcalc", "galculator", "mate-calc"]),
    "paint": ("പെയിന്റ്", ["paint", "പെയിന്റ്"], "mspaint.exe", ["pinta", "kolourpaint", "drawing", "gimp"]),
    "files": ("ഫയൽ എക്സ്പ്ലോറർ", ["files", "explorer", "ഫയലുകൾ", "ഫയൽ", "folder"], "explorer.exe",
              ["nautilus", "dolphin", "thunar", "nemo", "pcmanfm", "xdg-open ~"]),
    "settings": ("സെറ്റിംഗ്സ്", ["settings", "സെറ്റിംഗ്സ്", "ക്രമീകരണം"], "ms-settings:",
                 ["gnome-control-center", "systemsettings", "xfce4-settings-manager"]),
}


def _start(win_target, linux_programs) -> bool:
    if os.name == "nt":
        os.startfile(win_target)
        return True
    for prog in linux_programs:
        cmd = prog.split()
        if shutil.which(cmd[0]):
            cmd = [os.path.expanduser(c) for c in cmd]
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
            return True
    return False


def run(ctx):
    words = ctx.text.split()
    for app_id, (name, keys, win_target, linux_programs) in APPS.items():
        if any(k in words for k in keys):
            if not ctx.local:
                return {"say": f"സുരക്ഷയ്ക്കായി, {name} ധനയുള്ള കമ്പ്യൂട്ടറിൽ നിന്ന് ചോദിച്ചാൽ മാത്രമേ തുറക്കൂ."}
            if not _start(win_target, linux_programs):
                return {"say": f"ക്ഷമിക്കണം, ഈ കമ്പ്യൂട്ടറിൽ {name} കണ്ടില്ല."}
            return {"say": f"ശരി, {name} തുറക്കുന്നു."}
    names = ", ".join(v[0] for v in APPS.values())
    return {"say": f"ഏത് ആപ്പ് തുറക്കണം? എനിക്ക് തുറക്കാൻ കഴിയുന്നവ: {names}."}
