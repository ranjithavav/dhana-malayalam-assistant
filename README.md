# Dhana — Malayalam Offline Voice Assistant

> **Status: phases 1–5 of 6 done.** Working now: hands-free "ഹേ ധന / Hey Dhana" wake word, voice input (mic button / hold Space) and voice replies
> (Mozhi Thara / Arjun), Malayalam / Manglish / mixed questions understood even when worded differently,
> browser skill editor (answers + Python), 11 starter skills incl. calculator, reminders, system info and
> opening apps, HTTPS for all devices.
> Coming next: phase 6 speed tuning and phone guide.
> Sections below marked *(phase N)* describe features that are not built yet.

Dhana is a fully offline voice assistant that understands **Malayalam and Manglish**, replies in a natural
Malayalam voice (**Mozhi TTS — Thara / Arjun**), and is used from **any browser on your network**.
It never generates free text: every answer is either a **predefined answer** or the output of a **Python skill** you create.

---

## Contents
1. [Features](#features)
2. [Requirements](#requirements)
3. [Setup (one time)](#setup-one-time)
4. [Starting Dhana](#starting-dhana)
5. [Using Dhana](#using-dhana)
6. [Creating skills](#creating-skills)
7. [Adding many questions and answers at once](#adding-many-questions-and-answers-at-once)
8. [Music](#music)
9. [Training the "Hey Dhana" wake word](#training-the-hey-dhana-wake-word)
10. [Using from phones and other PCs](#using-from-phones-and-other-pcs)
11. [Configuration](#configuration)
12. [Troubleshooting](#troubleshooting)
13. [Project layout](#project-layout)
14. [Models and licenses](#models-and-licenses)

---

## Features
- **Wake word "Hey Dhana"** (ഹേ ധന) — detected on the device itself (in the browser); nothing is sent until you say it
- **Speech input** in Malayalam and Manglish (fine-tuned Malayalam Whisper on GPU)
- **Typed input** in Malayalam script or Manglish (`samayam ethra`, `time എത്ര`, `സമയം എത്ര` all work)
- **Natural Malayalam voice** — Mozhi TTS voices Thara and Arjun, numbers/dates/times spoken as words
- **Predefined answers + Python skills**, created and tested in the browser (admin only)
- **Bulk questions & answers** — paste hundreds of Q&A pairs in Admin → Q&A
- **Malayalam panchangam** — Kollavarsham date, naal, tithi, Rahu kalam, sunrise, next pournami / amavasi / ekadashi
- **Music** from your own `music` folder (romantic, devotional, children, …), played on the device that asked
- **Expressive eyes** that look around, listen, think, smile while talking, and sway to music
- **Fast** — cached audio for fixed answers, streaming audio for script answers (~1–1.5 s end to end)
- **Fully offline** after setup; internet is only needed once to download models

---

## Requirements
| Item | Minimum |
|---|---|
| OS | **Windows 10/11** (64-bit) or **Linux** 64-bit (e.g. Ubuntu 22.04 / 24.04, Debian, Fedora, Mint) |
| GPU | NVIDIA, 6 GB VRAM (tested target: RTX 3050 6 GB) with a recent driver. Without a GPU it runs on CPU, but much slower. |
| RAM | 16 GB recommended |
| Disk | ~15 GB free (models + Python packages) |
| Python | **3.13** or **3.12** (3.14+ lack ML library support) |
| Browser | Chrome, Edge or Firefox (desktop or Android); Safari on iPhone |
| Accounts | A free Hugging Face account (needed once, to download the gated Mozhi model) |

---

## Setup (one time)

Every step has a **Windows** command (PowerShell) and a **Linux** command (bash/terminal). Run them inside the
project folder, e.g. `C:\Projects\AI-Assistant` on Windows or `~/AI-Assistant` on Linux.
Elsewhere in this README paths are written Windows-style (`skills\qa`); on Linux read them with `/` (`skills/qa`).

### 1. Install Python and the NVIDIA driver

**Windows** — Python (skip if `py -3.13 --version` already works); the NVIDIA driver comes from nvidia.com or GeForce Experience:
```powershell
winget install Python.Python.3.13
```

**Linux (Ubuntu / Debian / Mint)** — Python 3.12 with venv, plus `curl` and `certutil` (used by the certificate step):
```bash
sudo apt update && sudo apt install -y python3.12 python3.12-venv curl libnss3-tools
```
Ubuntu 22.04 has no `python3.12` package; add it first with `sudo add-apt-repository ppa:deadsnakes/ppa`.
**Fedora:** `sudo dnf install -y python3.13 curl nss-tools`.

NVIDIA driver on Ubuntu (skip if `nvidia-smi` already shows your GPU), then reboot:
```bash
sudo ubuntu-drivers install
```
You do **not** need the CUDA toolkit on either system — the needed CUDA libraries come with PyTorch.

### 2. Get the project and create the virtual environment
Copy the `AI-Assistant` folder to the PC, open a terminal inside it, then:

**Windows**
```powershell
py -3.13 -m venv .venv
```
```powershell
.\.venv\Scripts\Activate.ps1
```
If PowerShell blocks the activation script, run this once, then activate again:
```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

**Linux** (use `python3.13` instead if that is what you installed)
```bash
python3.12 -m venv .venv && source .venv/bin/activate
```
```bash
chmod +x start.sh scripts/make_cert.sh
```

From here on, the commands assume the environment is **active** (the prompt starts with `(.venv)`); after
closing the terminal, activate it again (`.\.venv\Scripts\Activate.ps1` or `source .venv/bin/activate`).

### 3. Install PyTorch with CUDA, then the other packages
Same commands on Windows and Linux:
```bash
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cu126
```
```bash
pip install -r requirements.txt
```
Then Mozhi TTS. Its package asks for Python ≤ 3.12 and older libraries, but it was tested to work with the
versions above, so it is installed without its own dependency pins:
```bash
pip install --no-deps --ignore-requires-python https://huggingface.co/nuhmanpk/mozhi-tts/resolve/main/dist/mozhi_tts-0.8.4-py3-none-any.whl
```
Check that the GPU is visible (should print `True`):
```bash
python -c "import torch; print(torch.cuda.is_available())"
```

### 4. Get access to Mozhi TTS (gated model)
1. Sign in at <https://huggingface.co> (create a free account if needed).
2. Open <https://huggingface.co/nuhmanpk/mozhi-tts-v1> and accept the model's terms.
3. Go to **Settings → Access Tokens** and create a token with **Read** permission.
4. Log in on this PC (choose *Paste an access token*, or *Log in with your browser*) — same on both systems:
```bash
hf auth login
```

### 5. Download all models
**Windows**
```powershell
python scripts\download_models.py
```
**Linux**
```bash
python scripts/download_models.py
```
This downloads into the `models` folder:
| Model | Purpose | Size |
|---|---|---|
| `nuhmanpk/mozhi-tts-v1` | Malayalam voice (Thara, Arjun) | ~520 MB |
| `adalat-ai/ct2-whisper-medium-ml-rmft` | Malayalam speech recognition | ~1.5 GB |
| `intfloat/multilingual-e5-small` (int8 ONNX) | Understanding questions worded differently | ~135 MB |
| openWakeWord feature models + ~80 h of everyday-sound features | "Hey Dhana" wake word (training data, used only on this PC) | ~800 MB |

Silero VAD (end-of-speech detection) is already included in faster-whisper. Manglish → Malayalam
transliteration uses the small model that comes with Mozhi.
Optional ONNX voice fallback (~164 MB): add `--with-onnx` to the command above.

Then train the "Hey Dhana" wake word once (~15 min the first time — it makes ~3,600 practice clips with
Mozhi; later retraining takes a few minutes). Same on both systems:
```bash
python -m dhana.wakeword.train
```

After this step you can disconnect from the internet. Dhana sets `HF_HUB_OFFLINE=1` at start-up so it never tries to go online.

### 6. Create the HTTPS certificate
Browsers only allow the microphone on `https://` (or `localhost`), so other devices need a certificate.
The script downloads **mkcert** into `tools` (on Linux it uses an installed `mkcert` if there is one), creates
Dhana's own certificate authority in `certs/ca`, and a certificate for this PC's name and LAN IPs in `certs`.
Run it again if this PC's IP address changes.

**Windows**
```powershell
.\scripts\make_cert.ps1
```
To also trust it on **this PC** (Windows shows a security prompt; click *Yes*):
```powershell
.\scripts\make_cert.ps1 -Install
```

**Linux**
```bash
./scripts/make_cert.sh
```
To also trust it on **this PC** (asks for your sudo password; covers the system, Chrome and Firefox):
```bash
./scripts/make_cert.sh --install
```

To trust it on other devices, see [Using from phones and other PCs](#using-from-phones-and-other-pcs).
Never share `certs/ca/rootCA-key.pem` — only `rootCA.pem` goes to other devices.

### 7. Set the admin password
Only the admin can create or edit skills (skills are Python code that runs on this PC).
```bash
python scripts/set_admin_password.py
```
(works on Windows too; `scripts\set_admin_password.py` is the same file)

### 8. Pre-generate voice cache
Creates audio for every predefined answer in both voices so they play instantly:
```bash
python scripts/build_voice_cache.py
```

---

## Starting Dhana
**Windows** — double-click **`start.bat`**, or:
```powershell
.\start.bat
```
**Linux**
```bash
./start.sh
```
The console shows the addresses, for example:
```
Dhana is running
  This PC:        https://localhost:8443
  Other devices:  https://192.168.1.20:8443
```
The first start takes ~20–40 s while models load onto the GPU. Keep the window open; close it (or press
Ctrl+C) to stop Dhana. For testing on this PC only, without a certificate: add `--http --port 8080`
(`python -m dhana --http --port 8080`, then open `http://localhost:8080`).

**Allow other devices through the firewall** (once):

*Windows* — in an **Administrator** PowerShell, and make sure your Wi-Fi network is set to **Private** in Windows settings:
```powershell
New-NetFirewallRule -DisplayName "Dhana Assistant" -Direction Inbound -Protocol TCP -LocalPort 8443 -Action Allow -Profile Private
```
*Linux with ufw* (Ubuntu; skip if `sudo ufw status` says *inactive*):
```bash
sudo ufw allow 8443/tcp
```
*Linux with firewalld* (Fedora):
```bash
sudo firewall-cmd --permanent --add-port=8443/tcp && sudo firewall-cmd --reload
```

**Start automatically (optional)**

*Windows:* press Win+R, type `shell:startup`, and put a shortcut to `start.bat` in that folder.

*Linux:* start Dhana with your desktop login (so "open app" can show windows) — create
`~/.config/systemd/user/dhana.service` with:
```ini
[Unit]
Description=Dhana Malayalam assistant
After=graphical-session.target

[Service]
ExecStart=%h/AI-Assistant/start.sh
Restart=on-failure

[Install]
WantedBy=default.target
```
(change `%h/AI-Assistant` if the folder is elsewhere), then:
```bash
systemctl --user daemon-reload && systemctl --user enable --now dhana
```
Logs: `journalctl --user -u dhana -f` (and `logs/dhana.log`).

### Windows and Linux differences
| Feature | Windows | Linux |
|---|---|---|
| "Open app" skill | Notepad, Calculator, Paint, File Explorer, Settings | The installed equivalent: gnome-text-editor / gedit / kate, gnome-calculator / kcalc, pinta / kolourpaint, nautilus / dolphin, GNOME / KDE settings. Edit `APPS` in `skills/open_app/handler.py` for others. |
| System info | Battery, C: drive, memory | Battery (laptops), disk of `/`, memory |
| Music folder in `config.yaml` | `D:\Songs` style paths | `/home/you/Music` style paths |
| Wake word training priority | below normal | `nice 10` |

Everything else (voices, speech recognition, skills, Q&A, panchangam, music, wake word, admin pages) is identical.

---

## Using Dhana

### Talking
1. Open the address in a browser and allow microphone access when asked.
2. Tap the **mic button** (or the orb), or **hold Space** on a computer.
3. Speak your request, e.g. *"ഇപ്പോൾ സമയം എത്രയായി?"* or *"ധന, ഇന്ന് ഏത് ദിവസമാണ്?"*
4. Stop talking — after ~0.7 s of silence Dhana stops recording, shows what it heard, and answers in voice and text.
   With Space held, recording stops when you release it.
5. Speaking or typing while Dhana talks interrupts her.

Typical speed on the RTX 3050: speech recognition ~0.7 s, first sound of the answer ~1 s after you stop talking.

**Dhana's eyes** show what she is doing: they look around (and follow your mouse) while waiting, grow big while
listening, glance up while thinking, smile while talking, tilt puzzled when she didn't understand, droop when something
went wrong, close happily and sway while music plays, and get sleepy after two quiet minutes. Tap the face to talk.

### "Hey Dhana" — hands-free
Turn on **ക്രമീകരണം → "ഹേ ധന" കേട്ടാൽ ഉണരുക**. From then on, while the page is open:
1. Say **"ഹേ ധന"** (or "Hey Dhana"). A soft two-note chime means Dhana is listening.
2. Say your request — straight away (*"ഹേ ധന, സമയം എത്ര"* in one breath works) or after the chime.
   You can pause after "ഹേ ധന" — Dhana waits up to 7 s for the question, and short pauses between words
   don't cut you off. If you only said "ഹേ ധന", she answers *"പറയൂ"* and keeps listening.

**How it decides you called:** the detector in the browser gives each moment a score. A very sure score wakes
Dhana at once. A "maybe" score sends the last 1.5 s to the Dhana PC, where speech recognition checks that the name
was really said ("ധന", "ഹേദന", …) — about 0.4 s, and nothing you say meanwhile is lost. This hears many more real
voices than the detector alone, while words like ധനം, ധനമന്ത്രി, ധന്യ or വേദന still don't wake it.

- The detector runs **inside the browser** (WebAssembly). Your sound leaves the device only after the chime.
  Browsers too old for that send the microphone sound to the Dhana PC instead, which detects the wake word
  there — Settings shows which one is used.
- While Dhana is thinking or speaking, the wake word is paused (tap the orb or mic to interrupt her).
- Phones stop the microphone when the screen turns off or the tab is in the background — keep Dhana open
  and on screen (e.g. a phone on a stand, plugged in).
- If it wakes up when nobody called, choose **Sensitivity: Low**; if it does not hear you, choose **High**,
  and record your own voice (next section) — that helps the most.
- To see what the detector hears: open the browser console (F12) and type `DhanaDebug.lastScore` right after
  saying "ഹേ ധന" (0 = nothing, 1 = sure). The Dhana window logs every server check as `Wake check: yes/no (heard …)`.

### The conversation on screen
Only the latest question and answer are shown: when you ask something new, the previous exchange slides away
and the new one appears.

### Typing
Type in the box at the bottom in Malayalam or Manglish and press **Enter**.
`samayam ethra`, `what time`, `സമയം എത്ര` all reach the same skill.

### Settings (ക്രമീകരണം button)
| Setting | Options |
|---|---|
| Voice | Thara / Arjun |
| Speaking speed | 0.8× – 1.3× |
| Speak replies | On / Off (off = text only) |
| Show what Dhana heard | On / Off |
| "Hey Dhana" wake word | On / Off, sensitivity Low / Normal / High |

Settings are stored per browser, so each person can choose their own voice.

### When Dhana does not understand
Dhana never guesses. It says *"മനസ്സിലായില്ല. വേറൊരു രീതിയിൽ ചോദിക്കാമോ?"*
The admin sees these questions under **Admin → Not understood** and can add each one, with one click, as a phrase of the right skill.

### How Dhana decides what you mean
Dhana never makes up answers and never guesses. For every question it tries, in order:

1. **Patterns** — a skill can declare text patterns; `12 times 12`, `15+27` always reach the calculator.
2. **Exact phrase** — also after turning Manglish into Malayalam (`samayam ethra` → സമയം എത്ര).
3. **Close spelling** (≥ 85 %) — handles typos and extra words (`ധന, ഇപ്പോൾ സമയം എത്രയായി?`).
4. **Same meaning** — a small offline language model (multilingual-e5-small) compares meaning:
   `ഇപ്പോൾ എത്ര മണിയായി`, `ippo ethra mani aayi`, `today which day` work without being listed.
   It is trusted alone only when very sure, otherwise only when the spelling check agrees.
5. Otherwise: *"മനസ്സിലായില്ല. വേറൊരു രീതിയിൽ ചോദിക്കാമോ?"* — and the question appears under **Admin → Not understood**.

On the test set in `tests\matching_cases.yaml` (38 questions worded differently from the skill phrases +
12 things Dhana cannot do): **35/38 understood, 0 wrong skill, 0 guesses** on the 12 it must refuse;
~40 ms per question on average. Check it yourself after changing skills or thresholds:
```powershell
.\.venv\Scripts\python.exe tests\eval_matching.py
```
The admin **Test** box shows the scores behind each decision.

### Starter skills
| Skill | Example |
|---|---|
| Greeting | "ഹലോ ധന", "good morning" |
| Time | "സമയം എത്രയായി" |
| Date / day | "ഇന്ന് എത്രാം തീയതി", "innu enthu divasam" |
| Calculator | "ഇരുപത്തഞ്ച് ഗുണം നാല്", "25 into 4", "pathu koottiyal anju", "50 divided by 5" |
| Reminder | "പത്ത് മിനിറ്റ് കഴിഞ്ഞ് ചായ കുടിക്കാൻ ഓർമ്മിപ്പിക്കൂ", "അര മണിക്കൂർ കഴിഞ്ഞ് ഓർമ്മിപ്പിക്കൂ", "remind me in 5 minutes" |
| System info | "ബാറ്ററി എത്ര ഉണ്ട്", "disk space", "മെമ്മറി എത്ര ഉണ്ട്" |
| Panchangam | "ഇന്നത്തെ പഞ്ചാംഗം", "ഇന്ന് ഏത് നാൾ", "naale ethu naal", "രാഹുകാലം എപ്പോൾ", "മലയാള മാസം ഏതാണ്", "അടുത്ത പൗർണ്ണമി എന്നാണ്", "amavasi ennanu", "ഏകാദശി എന്നാണ്", "sunrise eppol" |
| Music | "പ്രണയ ഗാനങ്ങൾ വെക്കൂ", "bhakthiganam vekku", "kuttikalude pattu vekku", "അടുത്ത പാട്ട്", "പാട്ട് നിർത്തൂ", "sound kurakku" — see [Music](#music) |
| Open app | "notepad തുറക്കൂ", "open calculator" — notepad, calculator, paint, files, settings |
| About Dhana, how are you, thanks, goodbye | "നീ ആരാണ്", "സുഖമാണോ", "നന്ദി", "ബൈ" |

- **Panchangam** is calculated on this PC (no internet) for the place in `config.yaml` (Thrissur by default), Kerala style:
  the month starts by the sankranti rule, and the day's naal is the one at sunrise unless it ends within 2 h 24 min of it.
  Times can differ by a minute or two from printed calendars; festival days are not included.
- **Reminders** are spoken in the browser that asked, when they are due — keep that Dhana page open
  (it checks every 15 s). Up to 7 days ahead.
- **Open app** only works when asked from the Dhana PC itself (`https://localhost:8443`). From phones or
  other PCs Dhana politely refuses, so nobody on the Wi-Fi can start programs on your computer.
  Add your own apps to the `APPS` list in `skills\open_app\handler.py`.

---

## Creating skills
Open **Admin** (`https://localhost:8443/admin`, admin password needed) → **Skills**.

- **+ New** → give a name (Malayalam is fine) and an ID (small English letters, e.g. `weather`), choose
  **Fixed answer** or **Python script**. New skills start *disabled* so a half-finished skill is never used.
- **Phrases** — what people say, one per line. Add 5–10, in Malayalam script *and* Manglish.
- **Responses** — what Dhana says, one per line; one is picked at random. `{name}` is filled by the script.
- **Patterns** *(advanced, optional)* — regular expressions; if one matches, this skill is always chosen.
- **Python script** — optional code editor (`def run(ctx):`). Syntax errors are shown with the line number
  and the skill is not saved until it is fixed.
- **Enabled** → **Save** (or Ctrl+S): the skill is live immediately, no restart.
- **Test** — try a phrase. It shows the reply and whether that phrase would actually reach this skill.
- **Delete** moves the skill to `skills\.trash\` (restore by moving the folder back).
- **Not understood** tab — questions nobody matched; pick a skill and click **Add** to teach Dhana that phrase.

Every skill is a folder in `skills\` — the editor writes the same files shown below, so you can also edit
them in any text editor; Dhana notices file changes within a second.

### Type 1 — Predefined answer (no code)
`skills\about_dhana\skill.yaml`
```yaml
id: about_dhana
name: ധനയെ പറ്റി
enabled: true
phrases:
  ml:
    - നീ ആരാണ്
    - നിന്റെ പേരെന്താ
  manglish:
    - nee aaranu
    - ninte peru entha
    - who are you
responses:            # one is picked at random, so replies don't sound robotic
  - ഞാൻ ധന, നിങ്ങളുടെ മലയാളം സഹായി.
  - എന്റെ പേര് ധന. എന്താ സഹായിക്കേണ്ടത്?
```

### Type 2 — Python script skill
`skills\time_now\skill.yaml`
```yaml
id: time_now
name: സമയം
enabled: true
handler: handler.py
phrases:
  ml: [സമയം എത്രയായി, ഇപ്പോൾ മണി എത്ര]
  manglish: [samayam ethra, time ethrayayi, what time is it]
responses:
  - ഇപ്പോൾ സമയം {time}.
  - സമയം {time} ആയി.
```
`skills\time_now\handler.py`
```python
from datetime import datetime
from dhana.speak import time_ml   # turns 10:30 into "പത്തര മണി"

def run(ctx):
    now = datetime.now()
    return {"time": time_ml(now.hour, now.minute)}
```

**What `run(ctx)` receives**
| Field | Meaning |
|---|---|
| `ctx.text` | What the user said (normalized Malayalam) |
| `ctx.raw_text` | Exactly what was heard/typed |
| `ctx.slots` | `{"numbers": [25, 4]}` — numbers in the sentence, from digits, Malayalam words or Manglish |
| `ctx.user` | Browser id, for per-person data |
| `ctx.local` | `True` when the request came from the Dhana PC itself (use it to guard risky actions) |
| `ctx.store` | Saved data for the skill: `ctx.store.get(key, default)`, `ctx.store.set(key, value)`, `.delete(key)`, `.keys()` |

**What it returns**: a `dict` whose keys fill `{placeholders}` in `responses`,
or `{"say": "full reply text"}` to skip templates.
Add `"_remind": {"in_seconds": 600, "text": "..."}` to schedule a spoken reminder for this browser.

Example — a counter that remembers:
```python
from dhana.speak import number_ml

def run(ctx):
    n = ctx.store.get("count", 0) + 1
    ctx.store.set("count", n)
    return {"say": f"ഇത് {number_ml(n)} തവണ ആയി."}
```

**Speech helpers** in `dhana.speak`: `number_ml(250)` → ഇരുനൂറ്റി അമ്പത്, `money_ml(250)` → ഇരുനൂറ്റി അമ്പത് രൂപ,
`time_ml(h, m)`, `date_ml(date)`, `weekday_ml(date)`, `duration_ml(seconds)`.
Reading numbers: `from dhana.nlu.numbers import find_numbers` → `find_numbers("നൂറ്റി ഇരുപത്തഞ്ച്")` = `[125]`.

### Rules for script skills
- Runs in a separate process with a **5 s timeout**; a crash or endless loop only fails that one request.
- Skills are real Python running on this PC with your user's rights — that is why only the admin can edit them.
- Must work offline. Use only the Python standard library and packages already in `requirements.txt`.
- Click **Test** in the editor to try a phrase; click **Save** and the skill is live immediately (no restart).
- Tip: add 5–10 phrases per skill, in both Malayalam script and Manglish, for best matching.

---

## Adding many questions and answers at once
For lots of fixed answers (office timings, family info, FAQs) use **Admin → Q&A** instead of making skills one by one.

1. Choose a collection (or **+ New collection** and give it a name).
2. Paste your questions and answers in any of these forms:
   ```
   Q: ഓഫീസ് എപ്പോൾ തുറക്കും
   Q: office eppol thurakkum          ← another way to ask the same thing
   A: രാവിലെ ഒമ്പത് മണിക്ക് തുറക്കും.

   ചോദ്യം: ലൈബ്രറി എവിടെയാണ്
   ഉത്തരം: രണ്ടാം നിലയിൽ.
   ആഴ്ചയിൽ ആറ് ദിവസം തുറക്കും.          ← a line without a prefix continues the answer

   പാർക്കിംഗ് ഉണ്ടോ ; parking undo | ഉണ്ട്, പുറകുവശത്ത്.
   ```
   Two columns copied from Excel or Google Sheets (question, answer) work too. Several `A:` lines = Dhana picks one.
3. Press **Check**: you see every question found, lines that were not understood, and questions that another skill
   already answers (e.g. "സമയം എത്ര" is already the time skill).
4. Press **Save**. Dhana learns them at once — also when asked a little differently, in Manglish or by voice.

Large dumps are fine: with ~2,500 questions (≈7,000 ways to ask) a question is matched in ~5 ms.
The first time, Dhana learns the new questions (~1 s per 300 questions on a 12-core PC); this is kept in
`data\cache\phrase_vectors.npz`, so restarts and later imports only learn what is new.

Asking the same question again replaces its old answer. **Export** gives the collection back as text to edit and
paste again (with *Replace everything*). Collections are stored as `skills\qa\<name>.yaml` and can be switched off
or deleted from the same page.

---

## Music
Put songs in the `music` folder; **each folder is a category**:
```
music\romantic\    music\devotional\    music\children\    music\old\   …any name you like
```
Then say or type *"പ്രണയ ഗാനങ്ങൾ വെക്കൂ"*, *"romantic songs vekku"*, *"bhakthiganam vekku"*, *"kuttikalude pattu vekku"*,
*"പാട്ട് വെക്കൂ"* (everything, shuffled) or the song's file name (*"ente_pattu.mp3"* → *"ente pattu vekku"*).
While playing: *"അടുത്ത പാട്ട്"*, *"മുമ്പത്തെ പാട്ട്"*, *"പാട്ട് ഒന്ന് നിർത്തിവെക്കൂ"*, *"പാട്ട് തുടരൂ"*, *"പാട്ട് നിർത്തൂ"*,
*"ശബ്ദം കൂട്ടൂ / sound kurakku"*, *"ഏതൊക്കെ പാട്ടുകൾ ഉണ്ട്"*.

- Music plays **in the browser that asked** (phone, laptop or the PC) with a small player bar; phones also show
  lock-screen controls. It gets quiet while Dhana listens or speaks, so "Hey Dhana, പാട്ട് നിർത്തൂ" works over it.
- Known category words in Malayalam/Manglish/English: romantic, devotional, children, sad, melody, old, film, folk,
  classical, dance. Other folder names work when you say the folder name.
- Formats: mp3, m4a/aac, ogg/opus, wav, flac, webm (mp3 and m4a play everywhere, including iPhone).
- Anyone who can open Dhana on your Wi-Fi can play these songs. Use a different folder with `music: folder:` in `config.yaml`.

---

## Training the "Hey Dhana" wake word
The model is trained on Mozhi's 9 voices saying "ഹേ ധന" (with pitch, speed, room echo, noise and phone-like
variations), ~2,500 other phrases including Dhana's own name without "hey", and ~80 hours of real everyday sound
that must **not** wake it. Training finds the everyday sounds the model confuses and trains again on them.

Measured on voices and sounds it never saw in training (noisy, quiet and echoing test audio):
| Sensitivity | Hears "Hey Dhana" | False wake-ups |
|---|---|---|
| High | ~86 % | ~2 per hour of TV / talk / music |
| Normal | ~75 % | ~0.5 per hour |
| Low | ~73 % | ≤ 0.5 per hour |

Dhana's own replies never woke it in testing. **It gets much better with your own voices** — do this once:

1. Open **Admin → Wake word**.
2. **Your voice:** press *Record*, wait for the beep, say *"ഹേ ധന"*. Repeat 20+ times — normal, soft, from across
   the room, quick and slow. Let everyone who will use Dhana record, on the devices they will use.
3. **Background sound** *(optional)*: record 30 s of your usual room sound (TV, fan, talking) without the wake word.
4. Press **Train now**. It takes a few minutes; Dhana keeps working and switches to the new model by itself.
5. **Try it**: press *Start listening* and say "ഹേ ധന" — the bar must cross the red line.

The same training from the command line:
```powershell
.\.venv\Scripts\python.exe -m dhana.wakeword.train
```
`--eval` trains with two Mozhi voices held back and reports how well it hears voices it has never heard.
Recordings are in `data\wakeword\positive` and `data\wakeword\background`; the model is
`models\wakeword\hey_dhana.json`.

---

## Using from phones and other PCs
1. Connect the device to the **same Wi-Fi** as the Dhana PC.
2. Install the certificate once so the mic works without warnings:
   - The file is `certs\ca\rootCA.pem` (Linux: `certs/ca/rootCA.pem`).
   - **Android:** copy the file to the phone → Settings → Security → Install certificate → CA certificate.
   - **iPhone:** AirDrop/email the file → install profile → Settings → General → About → Certificate Trust Settings → enable it.
   - **Windows PC:** double-click → Install Certificate → *Trusted Root Certification Authorities*.
   - **Linux PC (Ubuntu/Debian):** `sudo cp rootCA.pem /usr/local/share/ca-certificates/dhana.crt && sudo update-ca-certificates`.
     Chrome and Firefox on Linux keep their own list: Chrome → Settings → Privacy and security → Security → Manage certificates →
     Authorities → Import; Firefox → Settings → Privacy & Security → Certificates → View Certificates → Authorities → Import
     (tick *Trust this CA to identify websites*).
   - **Mac:** double-click → Keychain Access → open the certificate → Trust → *Always Trust*.
3. Open `https://<PC-IP>:8443` (shown when Dhana starts) and allow the microphone.

Regular users can talk and type. Only the admin can open **Admin** pages.
Several people can use Dhana at the same time; voice requests share the GPU in a queue.

---

## Configuration
`config.yaml` (restart Dhana after changing it)
```yaml
server:
  host: 0.0.0.0
  port: 8443
voice:
  default: thara          # thara | arjun
  speed: 1.0              # 0.7 .. 1.4
  device: cuda            # cuda | cpu
asr:
  model: medium
  device: cuda
  compute_type: float16   # fastest on RTX 3050 (~0.7 s per question)
  beam_size: 1
  max_seconds: 20         # longest single recording
matching:                 # stricter = fewer guesses, more "didn't understand"
  strong_fuzzy: 0.85
  use_embeddings: true
  meaning_min: 0.95
  meaning_gap: 0.02
  agree_fuzzy: 0.80
  agree_min: 0.92
  min_confidence: 0.72    # only used when use_embeddings is false
skills:
  timeout_seconds: 5
panchangam:               # place for sunrise, Rahu kalam, Gulika, Yamagandam (IST)
  place: Thrissur
  lat: 10.5276
  lon: 76.2144
music:
  folder: music           # relative to the Dhana folder, or a full path like D:\Songs
```

---

## Troubleshooting
| Problem | Fix |
|---|---|
| Mic button does nothing on phone | Page must be `https://`. Install the certificate (see above). |
| Linux: `libcudnn_ops.so.9` / `libcublas.so.12` not found | Start with `./start.sh` (it points to PyTorch's CUDA libraries). If it still fails: `pip install nvidia-cudnn-cu12==9.* nvidia-cublas-cu12`. |
| Linux: `nvidia-smi` not found / GPU not used | Install the NVIDIA driver (`sudo ubuntu-drivers install`) and reboot. Secure Boot may ask you to enrol a key. |
| Linux: "open app" does nothing | Dhana must run inside your desktop session (start it from a desktop terminal or the systemd *user* service), and the app must be installed. |
| Linux: other devices can't connect | `sudo ufw allow 8443/tcp` (or firewalld, see Starting Dhana); check `hostname -I` shows the LAN IP and re-run `./scripts/make_cert.sh` if it changed. |
| `torch.cuda.is_available()` is `False` | Update the NVIDIA driver (Windows: nvidia.com; Linux: `nvidia-smi` must work); reinstall torch with the `cu126` command. |
| Mozhi download says 401/403 | Accept the terms on the model page and run `hf auth login` again. |
| Other devices can't connect (Windows) | Check the firewall rule and that Wi-Fi is a *Private* network. |
| Wrong words recognised | Speak closer to the mic; turn on **Show what Dhana heard** to see the text. |
| A question is not understood | Admin → **Not understood** → add it as a phrase to the right skill. |
| Dhana picks the wrong skill | Add better phrases to the right skill, or a **pattern**; run `tests\eval_matching.py`. |
| "Hey Dhana" wakes up by itself / does not react | **Settings → Sensitivity** Low / High; record your voice and background sound in **Admin → Wake word** and retrain. |
| "Hey Dhana" stops working on a phone | The phone turned the mic off (screen off / other app). Bring the page back; it restarts by itself. |
| Out of GPU memory | Use the medium speech model, close other GPU apps, or set `voice: onnx` in config. To run the voice on the CPU without editing the config, start with the environment variable `DHANA_TTS_DEVICE=cpu` (also `DHANA_ASR_DEVICE`). |
| Calling "ഹേ ധന" does nothing | Check **Settings → "ഹേ ധന" കേട്ടാൽ ഉണരുക** is on and its note says it is listening (on phones tap the page once). Try **Sensitivity: High**, record 20+ samples of your voice in **Admin → Wake word** and retrain. The Dhana window shows `Wake check:` lines when the detector nearly woke. |
| Dhana stops listening in the middle of a sentence | It waits ~1.2 s of silence for short sentences and ~0.85 s for longer ones; speak a little closer to the mic, or on a computer hold **Space** while you talk — then it listens until you let go. |
| Skill error in the editor | The **Test** panel shows the Python traceback. |
| Music doesn't start on a phone | Tap the page once (phones block sound until you touch the page), or press ▶ on the player bar. |
| "No songs" though the folder has files | Check the format (mp3/m4a are safest) and that the files are inside `music\<category>\`. |

Logs are in `logs\dhana.log`.

---

## Project layout
```
AI-Assistant/
├─ start.bat              start Dhana (Windows)
├─ start.sh               start Dhana (Linux)
├─ config.yaml            settings
├─ requirements.txt
├─ dhana/                 server code (FastAPI)
│  ├─ asr/                speech recognition + VAD
│  ├─ tts/                Mozhi TTS adapter + audio cache
│  ├─ nlu/                clean-up, Manglish→Malayalam, numbers, skill matching
│  ├─ skills/             skill loader + sandboxed runner
│  ├─ wakeword/           "Hey Dhana": features, training, server fallback
│  └─ speak/              Malayalam numbers, dates, times as words
├─ web/                   browser interface (HTML/JS/CSS, fonts, offline libraries)
├─ skills/                your skills (one folder each); skills/qa/ = imported Q&A collections
├─ music/                 your songs, one folder per category
├─ models/                downloaded models (offline)
├─ certs/                 HTTPS certificates
├─ data/                  SQLite database, voice cache
├─ scripts/               setup, download, certificate tools (make_cert.ps1 Windows, make_cert.sh Linux)
├─ tests/                 matching test set + evaluation script
└─ logs/
```

---

## Models and licenses
| Component | Source | Notes |
|---|---|---|
| Mozhi TTS + Manglish transliterator | [nuhmanpk/mozhi-tts-v1](https://huggingface.co/nuhmanpk/mozhi-tts-v1) | CC-BY-SA-4.0, gated. Credit "Mozhi-TTS by Nuhman PK" and mark audio as AI-generated (the chat page does both). |
| Speech recognition | [adalat-ai/ct2-whisper-medium-ml-rmft](https://huggingface.co/adalat-ai/ct2-whisper-medium-ml-rmft) | See the model card for its license |
| Meaning matching | [intfloat/multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) | MIT |
| Code editor | [CodeMirror 5](https://codemirror.net/5/) | MIT (bundled in `web\vendor`) |
| Font | [Noto Sans Malayalam](https://github.com/notofonts/malayalam) | SIL Open Font License |
| Wake word | Feature models from [openWakeWord](https://github.com/dscripka/openWakeWord) (Apache-2.0, based on Google's speech_embedding); classifier trained here | Training negatives: [openwakeword_features](https://huggingface.co/datasets/davidscripka/openwakeword_features) validation set, **CC-BY-NC-SA-4.0 (non-commercial)** — used only for training, not shipped. |
| Wake word in browser | [onnxruntime-web](https://github.com/microsoft/onnxruntime) | MIT (bundled in `web\vendor`) |
| VAD | Silero VAD | MIT |
| Panchangam astronomy | [PyEphem](https://rhodesmill.org/pyephem/) | MIT |
| Certificates | [mkcert](https://github.com/FiloSottile/mkcert) | BSD-3 (downloaded by the certificate script) |

Dhana is intended for personal / home use. Check each model's license before any commercial use.
