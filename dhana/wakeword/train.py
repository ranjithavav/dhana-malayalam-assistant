"""Train the "Hey Dhana" wake word.

    python -m dhana.wakeword.train            train on everything, write models/wakeword/hey_dhana.json
    python -m dhana.wakeword.train --eval     hold out 2 synthetic voices and report how well it generalises (no save)
    python -m dhana.wakeword.train --regen    make the synthetic voice clips again

Training data
  positive   Mozhi saying "Hey Dhana" (9 speakers, emotions, speeds)  +  your recordings (data/wakeword/positive)
  negative   ~10 h of real speech / music / noise features (openWakeWord validation set, CC-BY-NC-SA, personal use)
             + Mozhi saying similar-sounding and everyday Malayalam + your background recordings (data/wakeword/background)
Every clip is augmented: pitch/speed, room echo, noise, phone-like sound, loudness.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
import wave
from pathlib import Path

import numpy as np

from . import CLASSIFIER, DATA_DIR, MODEL_DIR, WINDOW

SR = 16000
SYN_DIR = DATA_DIR / "synthetic"
POS_DIR = DATA_DIR / "positive"
BG_DIR = DATA_DIR / "background"
STATUS = DATA_DIR / "status.json"
NEG_FEATURES = MODEL_DIR / "train" / "negative_features.npy"
ACAV = MODEL_DIR / "train" / "acav_features.npy"   # optional: scripts/download_wakeword_negatives.py
SYN_VERSION = 1

POS_TEXTS = ["ഹേ ധന", "ഹേയ് ധന", "ഹേ ധനാ", "ഹേയ് ധനാ", "ഹെയ് ധന", "ഹേ, ധന", "ഹേ ധന.", "ഹേ ധനാ!",
             "ഹേ ധന?", "hey dhana", "hey dhanaa", "Hey, Dhana!"]
HARD_NEG = ["ധന", "ധനാ", "എന്റെ പേര് ധന", "ഞാൻ ധന", "ഹേ", "ഹേയ്", "ഹലോ", "ഹായ്", "ഹേ ധനം", "ധനം", "ധന്യ",
            "ഹേ ധന്യ", "ഹേ ദിന", "ഹേ ദാസ", "ഹേ മന", "ഹേ ഡാ", "ഹേ നന്ദന", "ഹേ ദീന", "ഹേ രമ", "ഹേ സന", "ഹേ വീണ",
            "ഹേ മീന", "ഹേ ഗണ", "ഹേ ജന", "ഹേ ഹന", "ധനകാര്യം", "ധനികൻ", "ധനുമാസം", "ഹേമന്ത്", "ഹേമ", "വേദന",
            "തന്ന", "വന്ന", "ചന്ദന", "പേ ധന", "എന്താ ധന", "ധന സഹായം", "ധനമന്ത്രി", "ഹേ ധനേഷ് എവിടെ",
            "hey siri", "ok google", "hey google", "alexa", "hey anna", "hey dinesh", "hey donna", "hey dad",
            "danger", "dinner", "hey man", "hey there", "hey, what's up", "hello dear", "hey dear"]
OK_START, OK_END = 0.0, 0.35   # windows ending 0-0.35 s after "Hey Dhana" ends are positive
NEG_BEFORE = 0.30              # windows ending >0.3 s before it ends (only part of the phrase) are negative
HISTORY = 32000                # a window covers ~2 s; clips are placed with at least this much audio before their end


# ---------------------------------------------------------------- progress (read by the admin page)
class Progress:
    def __init__(self, quiet: bool = False) -> None:
        self.quiet, self.log, self.t0 = quiet, [], time.time()

    def __call__(self, msg: str, frac: float | None = None, state: str = "running", **extra) -> None:
        line = f"[{time.time() - self.t0:5.0f}s] {msg}"
        self.log.append(line)
        if not self.quiet:
            print(line, flush=True)
        STATUS.parent.mkdir(parents=True, exist_ok=True)
        data = {"state": state, "message": msg, "progress": frac, "log": self.log[-40:], "pid": os.getpid(),
                "started": self.t0, "updated": time.time(), **extra}
        tmp = STATUS.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, STATUS)


# ---------------------------------------------------------------- audio helpers
def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError(f"{path.name}: need 16-bit PCM")
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
        if w.getnchannels() > 1:
            a = a.reshape(-1, w.getnchannels()).mean(1)
        sr = w.getframerate()
    return resample(a, sr, SR) if sr != SR else a


def write_wav(path: Path, audio: np.ndarray) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes(np.clip(audio, -32768, 32767).astype(np.int16).tobytes())


def resample(a: np.ndarray, sr_from: int, sr_to: int) -> np.ndarray:
    import torch
    import torchaudio.functional as AF
    return AF.resample(torch.from_numpy(np.ascontiguousarray(a, np.float32)), sr_from, sr_to).numpy()


def trim(a: np.ndarray, top_db: float = 35.0) -> np.ndarray:
    """Cut leading/trailing silence (10 ms frames quieter than peak - top_db)."""
    if len(a) < 320:
        return a
    n = len(a) // 160
    e = 10 * np.log10((a[:n * 160].reshape(n, 160) ** 2).mean(1) + 1e-6)
    on = np.where(e > e.max() - top_db)[0]
    if not len(on):
        return a
    return a[max(0, on[0] - 3) * 160:min(n, on[-1] + 4) * 160]


def save_clips(path: Path, clips: list[np.ndarray], tags: list[str]) -> None:
    lens = np.array([len(c) for c in clips], np.int64)
    np.savez(path, audio=np.concatenate(clips).astype(np.int16), lens=lens, tags=np.array(tags), version=SYN_VERSION)


def load_clips(path: Path) -> tuple[list[np.ndarray], list[str]]:
    z = np.load(path)
    if int(z["version"]) != SYN_VERSION:
        raise ValueError("old synthetic data")
    edges = np.concatenate([[0], np.cumsum(z["lens"])])
    a = z["audio"].astype(np.float32)
    return [a[edges[i]:edges[i + 1]] for i in range(len(z["lens"]))], [str(t) for t in z["tags"]]


# ---------------------------------------------------------------- synthetic speech (Mozhi)
def everyday_sentences(rng: random.Random) -> list[str]:
    import yaml

    from .. import ROOT
    out = []
    for f in (ROOT / "skills").glob("*/skill.yaml"):
        meta = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        for k in ("phrases", "responses"):
            for p in meta.get(k) or []:
                if isinstance(p, str) and "{" not in p:
                    out.append(p)
    cases = ROOT / "tests" / "matching_cases.yaml"
    if cases.exists():
        out += [c["q"] for c in yaml.safe_load(cases.read_text(encoding="utf-8"))["cases"]]
    out += ["ഇന്ന് നല്ല മഴ പെയ്തു.", "നാളെ രാവിലെ ഓഫീസിൽ പോകണം.", "ചായ കുടിച്ചോ?", "അമ്മ വിളിച്ചിരുന്നു.",
            "കുട്ടികൾ സ്കൂളിൽ പോയി.", "ടിവിയിൽ വാർത്ത കാണുകയാണ്.", "എനിക്ക് വിശക്കുന്നു.", "ബസ് വൈകിയാണ് വന്നത്.",
            "മോനേ, ഇങ്ങോട്ട് വാ.", "അവൻ ഇതുവരെ വന്നില്ല.", "പാട്ട് നല്ലതാണ്.", "ഫോൺ ചാർജ് ചെയ്യണം."]
    try:  # random word strings from the transliteration dictionary: lots of different Malayalam sounds
        from mozhi_tts import manglish as mg
        words = [w for w in set(mg.LEXICON.values()) if isinstance(w, str) and 1 < len(w) < 14]
        words = [w for w in words if "ധന" not in w]
        for _ in range(420):
            out.append(" ".join(rng.sample(words, rng.randint(3, 8))))
    except Exception as e:
        print("word list not available:", e)
    wake = ("ഹേ ധന", "ഹേയ് ധന", "ഹെയ് ധന", "ഹേ, ധന", "hey dhana", "hey, dhana")
    return [s for s in dict.fromkeys(out) if not any(w in s.lower() for w in wake)]


def make_synthetic(progress: Progress, regen: bool = False) -> None:
    files = {"pos": SYN_DIR / "positive.npz", "hard": SYN_DIR / "hard_negative.npz", "talk": SYN_DIR / "talk.npz"}
    if not regen and all(f.exists() for f in files.values()):
        try:
            load_clips(files["pos"])
            return
        except Exception:
            pass
    import torch
    import mozhi_tts

    from .. import ROOT
    SYN_DIR.mkdir(parents=True, exist_ok=True)
    progress("Loading Mozhi to make practice voices (first time only)…", 0.02)
    tts = mozhi_tts.load(model=str(ROOT / "models" / "tts" / "mozhi-tts-v1"),
                         device="cuda" if torch.cuda.is_available() else "cpu", backend="torch",
                         manglish=True, progress=False)
    rng = random.Random(7)
    voices, presets = list(tts.voices), dict(tts.presets)

    def say(text, voice, emotion, speed):
        a, sr = tts(text, voice=voice, emotion=emotion, speed=speed)
        return resample(np.asarray(a, np.float32) * 32767.0, sr, SR)

    jobs = {"pos": [], "hard": [], "talk": []}
    for v in voices:
        styles = [None] + presets.get(v, [])
        for t in POS_TEXTS:
            for _ in range(10):
                jobs["pos"].append((t, v, rng.choice(styles), rng.uniform(0.8, 1.3)))
        for t in HARD_NEG:
            for _ in range(3):
                jobs["hard"].append((t, v, rng.choice(styles), rng.uniform(0.8, 1.3)))
    for s in everyday_sentences(rng):
        for _ in range(2):
            v = rng.choice(voices)
            jobs["talk"].append((s, v, rng.choice([None] + presets.get(v, [])), rng.uniform(0.85, 1.25)))
    total, done = sum(len(j) for j in jobs.values()), 0
    for kind, todo in jobs.items():
        clips, tags = [], []
        for t, v, emo, sp in todo:
            try:
                clips.append(say(t, v, emo, sp))
                tags.append(v)
            except Exception as e:
                print(f"skip {t!r} {v}: {e}")
            done += 1
            if done % 100 == 0:
                progress(f"Making practice voices {done}/{total}", 0.02 + 0.4 * done / total)
        save_clips(files[kind], clips, tags)
    del tts
    torch.cuda.empty_cache()


# ---------------------------------------------------------------- augmentation
class Augment:
    def __init__(self, rng: np.random.Generator, beds: list[np.ndarray], babble: list[np.ndarray]) -> None:
        self.rng, self.beds, self.babble = rng, beds, babble

    def noise(self, n: int) -> np.ndarray:
        r = self.rng
        kind = r.choice(["white", "pink", "brown", "hum", "bed", "babble"], p=[.12, .2, .12, .08, .28, .2])
        if kind == "bed" and self.beds:
            b = self.beds[r.integers(len(self.beds))]
            if len(b) > n:
                s = r.integers(len(b) - n)
                return b[s:s + n].copy()
            return np.resize(b, n).astype(np.float32)
        if kind == "babble" and self.babble:
            out = np.zeros(n, np.float32)
            for _ in range(r.integers(1, 4)):
                c = self.babble[r.integers(len(self.babble))]
                s = r.integers(0, max(1, n - 1))
                m = min(len(c), n - s)
                out[s:s + m] += c[:m] * r.uniform(0.3, 1.0)
            return out
        if kind == "hum":
            t = np.arange(n) / SR
            f = r.choice([50.0, 60.0, 100.0, 120.0])
            return sum(np.sin(2 * np.pi * f * k * t + r.uniform(0, 6)) / k for k in range(1, 5)).astype(np.float32) \
                + 0.1 * r.standard_normal(n).astype(np.float32)
        w = r.standard_normal(n).astype(np.float32)
        if kind == "white":
            return w
        spec = np.fft.rfft(w)
        f = np.maximum(np.fft.rfftfreq(n, 1 / SR), 20.0)
        spec /= np.sqrt(f) if kind == "pink" else f
        return np.fft.irfft(spec, n).astype(np.float32)

    def reverb(self, a: np.ndarray) -> np.ndarray:
        r = self.rng
        rt60 = r.uniform(0.15, 0.8)
        n = int(rt60 * SR)
        t = np.arange(n) / SR
        ir = r.standard_normal(n) * np.exp(-6.9 * t / rt60)
        ir[0] = r.uniform(1.0, 4.0)
        ir /= np.sqrt((ir ** 2).sum())
        m = len(a) + n - 1
        size = 1 << (m - 1).bit_length()
        out = np.fft.irfft(np.fft.rfft(a, size) * np.fft.rfft(ir, size), size)[:len(a)]
        return out.astype(np.float32)

    @staticmethod
    def rms(a):
        return float(np.sqrt((a.astype(np.float64) ** 2).mean() + 1e-9))

    def voice(self, a: np.ndarray) -> np.ndarray:
        """Change the speaker a little: pitch+speed together, echo, phone band."""
        r = self.rng
        if r.random() < 0.6:
            a = resample(a, SR, int(round(SR * r.uniform(0.88, 1.12) / 100)) * 100)
        if r.random() < 0.4:
            a = self.reverb(a)
        if r.random() < 0.15:  # phone / cheap mic
            spec = np.fft.rfft(a)
            f = np.fft.rfftfreq(len(a), 1 / SR)
            spec[(f < r.uniform(150, 400)) | (f > r.uniform(3200, 5000))] *= 0.05
            a = np.fft.irfft(spec, len(a)).astype(np.float32)
        return a

    def place(self, total: int, parts: list[tuple[int, np.ndarray]], snr: float | None) -> np.ndarray:
        """Put clips at offsets on a noise bed; overall level like a real microphone."""
        r = self.rng
        out = np.zeros(total, np.float32)
        speech_rms = []
        for off, c in parts:
            s, e = max(0, off), min(total, off + len(c))
            if e > s:
                out[s:e] += c[s - off:e - off]
                speech_rms.append(self.rms(c))
        level = 10 ** (r.uniform(-38, -14) / 20) * 32767  # speech level in dBFS
        ref = max(speech_rms) if speech_rms else 1.0
        out *= level / max(ref, 1e-3)
        if snr is not None:
            nz = self.noise(total)
            out += nz * (level / 10 ** (snr / 20)) / max(self.rms(nz), 1e-3)
        elif r.random() < 0.8:  # always a little mic hiss
            out += r.standard_normal(total).astype(np.float32) * level * 10 ** (-r.uniform(35, 60) / 20)
        return np.clip(out, -32768, 32767)

    def snr(self):
        return None if self.rng.random() < 0.25 else float(self.rng.uniform(3, 30))


def window_ends(n_emb: int) -> np.ndarray:
    """Sample index where the 16-embedding window ending at embedding j stops (j = 15..n_emb-1)."""
    j = np.arange(WINDOW - 1, n_emb)
    return j, 1280 * j + 13840


def windows(emb: np.ndarray, js: np.ndarray) -> np.ndarray:
    return np.stack([emb[j - WINDOW + 1:j + 1] for j in js]) if len(js) else np.zeros((0, WINDOW, 96), np.float32)


# ---------------------------------------------------------------- feature sets (parallel: ONNX Runtime and numpy FFT release the GIL)
EMPTY = np.zeros((0, WINDOW, 96), np.float32)
WORKERS = max(2, min(10, (os.cpu_count() or 4) - 2))


def pmap(fn, items: list, progress=None, label: str = "", frac=(None, None)) -> list:
    from concurrent.futures import ThreadPoolExecutor
    out, n = [], len(items)
    with ThreadPoolExecutor(WORKERS) as ex:
        for i, r in enumerate(ex.map(fn, items)):
            out.append(r)
            if progress and (i + 1) % 250 == 0:
                f0, f1 = frac
                progress(f"{label} {i + 1}/{n}", None if f0 is None else f0 + (f1 - f0) * (i + 1) / n)
    return out


def _cat(xs):
    xs = [x for x in xs if len(x)]
    return np.concatenate(xs) if xs else EMPTY


class Maker:
    """Builds augmented sound around clips and turns it into classifier windows."""

    def __init__(self, feats, beds, babble, seed: int) -> None:
        self.feats, self.beds, self.babble = feats, beds, babble
        self.seq = np.random.SeedSequence(seed)

    def aug(self, k: int) -> Augment:
        return Augment(np.random.default_rng([self.seq.entropy, k]), self.beds, self.babble)

    def positive(self, task):
        """task = (index, clip) -> (positive windows, 'too early' negative windows, n positives)"""
        k, clip = task
        aug = self.aug(k)
        r = aug.rng
        c = aug.voice(trim(clip))
        pre = max(int(0.1 * SR), HISTORY - len(c)) + int(r.uniform(0.0, 0.8) * SR)
        post = int(r.uniform(0.6, 0.9) * SR)
        parts = [(pre, c)]
        talk = self.babble
        if r.random() < 0.3 and talk:  # "Hey Dhana, samayam ethra" in one breath
            t = talk[r.integers(len(talk))]
            parts.append((pre + len(c) + int(r.uniform(0.05, 0.3) * SR), aug.voice(t)))
        if r.random() < 0.15 and talk:  # someone was talking just before
            t = talk[r.integers(len(talk))]
            parts.append((pre - len(t) - int(r.uniform(0.2, 0.6) * SR), t))
        audio = aug.place(pre + len(c) + post, parts, aug.snr())
        emb = self.feats.embeddings(audio)
        js, ends = window_ends(len(emb))
        end = pre + len(c)
        ok = (ends >= end + OK_START * SR) & (ends <= end + OK_END * SR)
        bad = ends <= end - NEG_BEFORE * SR
        return windows(emb, js[ok]), windows(emb, js[bad][-3:]), int(ok.sum())

    def negative(self, task):
        k, clip, stride = task
        aug = self.aug(k)
        r = aug.rng
        c = aug.voice(trim(clip))
        pre = max(int(0.1 * SR), HISTORY - len(c)) + int(r.uniform(0.0, 0.8) * SR)
        post = int(r.uniform(0.2, 0.8) * SR)
        emb = self.feats.embeddings(aug.place(pre + len(c) + post, [(pre, c)], aug.snr()))
        js, _ = window_ends(len(emb))
        return windows(emb, js[::stride])

    def noise(self, k):
        aug = self.aug(k)
        audio = aug.place(3 * SR, [], float(aug.rng.uniform(-10, 10)))
        audio *= 10 ** (aug.rng.uniform(-25, 0) / 20)
        emb = self.feats.embeddings(audio)
        js, _ = window_ends(len(emb))
        return windows(emb, js[::3])

    def background(self, task):
        b, gain_db = task
        emb = self.feats.embeddings(np.clip(b * 10 ** (gain_db / 20), -32768, 32767))
        js, _ = window_ends(len(emb))
        return windows(emb, js)


def positive_windows(mk: Maker, clips, copies, base, progress=None, label="", frac=(None, None)):
    tasks = [(base + i * copies + c, clip) for i, clip in enumerate(clips) for c in range(copies)]
    res = pmap(mk.positive, tasks, progress, label, frac)
    return _cat([r[0] for r in res]), _cat([r[1] for r in res]), [r[2] for r in res]


def negative_windows(mk: Maker, clips, copies, base, stride=2, progress=None, label="", frac=(None, None)):
    tasks = [(base + i * copies + c, clip, stride) for i, clip in enumerate(clips) for c in range(copies)]
    return _cat(pmap(mk.negative, tasks, progress, label, frac))


# ---------------------------------------------------------------- model
def build_net(h: int = 64):
    import torch.nn as nn
    return nn.Sequential(nn.Flatten(), nn.Linear(WINDOW * 96, h), nn.LayerNorm(h), nn.ReLU(), nn.Dropout(0.25),
                         nn.Linear(h, h), nn.LayerNorm(h), nn.ReLU(), nn.Dropout(0.25), nn.Linear(h, 1))


def export(net) -> dict:
    lin = [m for m in net if m.__class__.__name__ == "Linear"]
    ln = [m for m in net if m.__class__.__name__ == "LayerNorm"]
    r = lambda t: np.round(t.detach().cpu().numpy().astype(np.float64), 6).tolist()
    layers = [{"w": r(lin[0].weight), "b": r(lin[0].bias), "g": r(ln[0].weight), "beta": r(ln[0].bias)},
              {"w": r(lin[1].weight), "b": r(lin[1].bias), "g": r(ln[1].weight), "beta": r(ln[1].bias)},
              {"w": r(lin[2].weight), "b": r(lin[2].bias)}]
    return {"layers": layers}


def train_net(sets: dict, real_neg, progress: Progress, steps: int = 7000, seed: int = 0, frac=(0.75, 0.95), label="Training",
              acav=None):
    import torch
    torch.manual_seed(seed)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    T = lambda a: torch.from_numpy(np.ascontiguousarray(a, np.float32)).to(dev)
    pos_syn, pos_real = T(sets["pos_syn"]), T(sets["pos_real"]) if len(sets["pos_real"]) else None
    negs = {k: T(sets[k]) for k in ("neg_talk", "neg_hard", "neg_early", "neg_noise", "neg_bg", "neg_mined")
            if len(sets.get(k, ()))}
    frames = T(real_neg)
    acav_t = torch.from_numpy(np.ascontiguousarray(acav)).to(dev) if acav is not None and len(acav) else None
    mix = {"neg_talk": 0.2, "neg_hard": 0.18, "neg_early": 0.1, "neg_noise": 0.05, "neg_bg": 0.12, "neg_mined": 0.15}
    mix = {k: v for k, v in mix.items() if k in negs}
    net = build_net().to(dev)
    opt = torch.optim.AdamW(net.parameters(), lr=1e-3, weight_decay=1e-3)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=2e-3, total_steps=steps)
    lossf = torch.nn.BCEWithLogitsLoss(reduction="none")
    B, ar = 1024, torch.arange(WINDOW, device=dev)

    def pick(x, n):
        return x[torch.randint(len(x), (n,), device=dev)]

    for step in range(steps):
        n_pos = B // 4
        xs, ys, ws = [], [], []
        if pos_real is not None:
            k = n_pos * 2 // 5
            xs += [pick(pos_syn, n_pos - k), pick(pos_real, k)]
        else:
            xs += [pick(pos_syn, n_pos)]
        n_neg = B - n_pos
        n_frames = n_neg - sum(int(n_neg * v) for v in mix.values())
        n_acav = n_frames * 2 // 3 if acav_t is not None else 0
        s = torch.randint(len(frames) - WINDOW, (n_frames - n_acav,), device=dev)
        xs.append(frames[s[:, None] + ar])
        if n_acav:
            xs.append(pick(acav_t, n_acav).float())
        for k, v in mix.items():
            xs.append(pick(negs[k], int(n_neg * v)))
        x = torch.cat(xs)
        y = torch.zeros(len(x), device=dev)
        y[:n_pos] = 1.0
        w = torch.ones(len(x), device=dev)
        w[n_pos:] = 1.0 + 2.0 * step / steps  # care more and more about false alarms
        x = x + 0.02 * torch.randn_like(x)
        net.train()
        loss = (lossf(net(x)[:, 0], y) * w).mean()
        opt.zero_grad()
        loss.backward()
        opt.step()
        sched.step()
        if step % 1000 == 0 or step == steps - 1:
            progress(f"{label}: step {step + 1}/{steps}, loss {loss.item():.4f}", frac[0] + (frac[1] - frac[0]) * step / steps)
    net.eval()
    return net


def predict(net, x: np.ndarray, batch: int = 8192) -> np.ndarray:
    import torch
    dev = next(net.parameters()).device
    out = []
    with torch.no_grad():
        for i in range(0, len(x), batch):
            out.append(torch.sigmoid(net(torch.from_numpy(np.ascontiguousarray(x[i:i + batch], np.float32)).to(dev))[:, 0]).cpu().numpy())
    return np.concatenate(out) if out else np.zeros(0)


def stream_scores(net, frames: np.ndarray) -> np.ndarray:
    idx = np.arange(len(frames) - WINDOW + 1)[:, None] + np.arange(WINDOW)
    out = []
    for i in range(0, len(idx), 20000):
        out.append(predict(net, frames[idx[i:i + 20000]]))
    return np.concatenate(out)


def alarms(scores: np.ndarray, thr: float, refractory: int = 25) -> int:
    """Count triggers like the live detector does (ignore 2 s after each one)."""
    hits, last = 0, -10 ** 9
    for i in np.where(scores >= thr)[0]:
        if i - last >= refractory:
            hits, last = hits + 1, i
    return hits


def calibrate(scores_neg: np.ndarray, hours: float) -> dict:
    levels = {"high": 2.0, "normal": 0.5, "low": 0.15}  # target false alarms per hour of normal sound
    grid = np.round(np.arange(0.2, 0.996, 0.005), 3)
    rate = {float(t): alarms(scores_neg, t) / hours for t in grid}
    out = {}
    for name, target in levels.items():
        ok = [t for t in grid if rate[float(t)] <= target]
        out[name] = float(ok[0]) if ok else 0.995
    out["normal"] = max(out["normal"], out["high"])
    out["low"] = max(out["low"], out["normal"])
    return {k: round(v, 3) for k, v in out.items()}, rate


# ---------------------------------------------------------------- main
def run(eval_mode: bool = False, regen: bool = False, quiet: bool = False) -> dict:
    try:
        st = json.loads(STATUS.read_text(encoding="utf-8"))
        if st.get("state") == "running" and st.get("pid") != os.getpid() and time.time() - float(st.get("updated", 0)) < 120:
            raise SystemExit("Another wake word training is running (Admin page or another window). Try again when it ends.")
    except (OSError, ValueError):
        pass
    progress = Progress(quiet)
    try:
        return _run(progress, eval_mode, regen)
    except Exception as e:
        progress(f"Training failed: {type(e).__name__}: {e}", None, state="error")
        raise


def _run(progress: Progress, eval_mode: bool, regen: bool) -> dict:
    from .features import Features
    from .model import WakeModel
    progress("Starting", 0.0)
    if not NEG_FEATURES.exists():
        raise FileNotFoundError(f"{NEG_FEATURES} missing — run: python scripts/download_models.py")
    make_synthetic(progress, regen)
    pos, pos_tags = load_clips(SYN_DIR / "positive.npz")
    hard, hard_tags = load_clips(SYN_DIR / "hard_negative.npz")
    talk, talk_tags = load_clips(SYN_DIR / "talk.npz")
    real_pos = [read_wav(p) for p in sorted(POS_DIR.glob("*.wav"))] if POS_DIR.exists() else []
    beds = [read_wav(p) for p in sorted(BG_DIR.glob("*.wav"))] if BG_DIR.exists() else []
    beds = [b for b in beds if len(b) > SR]
    progress(f"Data: {len(pos)} practice 'Hey Dhana', {len(real_pos)} recorded by you, "
             f"{len(hard) + len(talk)} other phrases, {sum(map(len, beds)) / SR:.0f} s of your background sound", 0.45)

    held = {"Kili", "Sooraj"} if eval_mode else set()
    split = lambda clips, tags: ([c for c, t in zip(clips, tags) if t not in held],
                                 [c for c, t in zip(clips, tags) if t in held])
    pos_tr, pos_te = split(pos, pos_tags)
    hard_tr, hard_te = split(hard, hard_tags)
    talk_tr, talk_te = split(talk, talk_tags)

    feats = Features(threads=1)
    mk = Maker(feats, beds, talk_tr, seed=1)
    sets = {}
    sets["pos_syn"], early, _ = positive_windows(mk, pos_tr, 4, 0, progress, "Practice 'Hey Dhana' clips", (0.45, 0.55))
    if real_pos:
        sets["pos_real"], early2, _ = positive_windows(mk, real_pos, max(8, 400 // len(real_pos)), 10 ** 6)
        early = _cat([early, early2])
    else:
        sets["pos_real"] = EMPTY
    sets["neg_early"] = early
    progress("Positive examples ready", 0.56)
    sets["neg_hard"] = negative_windows(mk, hard_tr, 2, 2 * 10 ** 6, 2, progress, "Similar-sounding phrases", (0.56, 0.64))
    sets["neg_talk"] = negative_windows(mk, talk_tr, 1, 3 * 10 ** 6, 3, progress, "Everyday talk", (0.64, 0.7))
    sets["neg_noise"] = _cat(pmap(mk.noise, list(range(4 * 10 ** 6, 4 * 10 ** 6 + 150))))
    sets["neg_bg"] = _cat(pmap(mk.background, [(b, g) for b in beds for g in (-6, 0, 6)]))
    progress("Features ready: " + ", ".join(f"{k} {len(v)}" for k, v in sets.items()), 0.72)

    frames = np.load(NEG_FEATURES, mmap_mode="r")
    cut = int(len(frames) * 0.8)
    train_frames, test_frames = np.asarray(frames[:cut]), np.asarray(frames[cut:])
    # train, then twice: find the real-world sounds the model confuses with "Hey Dhana" and train again with them
    acav = np.load(ACAV, mmap_mode="r") if ACAV.exists() else None
    if acav is not None:
        acav = np.asarray(acav)
        progress(f"Using {len(acav) * 1.28 / 3600:.0f} more hours of everyday sound", None)
    net = train_net(sets, train_frames, progress, frac=(0.72, 0.79), label="Training (round 1/3)", acav=acav)
    mined = []
    for rnd in (2, 3):
        sc = stream_scores(net, train_frames)
        idx = np.argsort(sc)[-6000:]
        mined.append(train_frames[idx[:, None] + np.arange(WINDOW)])
        n_conf = int((sc > 0.5).sum())
        if acav is not None:
            sa = np.concatenate([predict(net, acav[i:i + 50000].astype(np.float32)) for i in range(0, len(acav), 50000)])
            mined.append(acav[np.argsort(sa)[-6000:]].astype(np.float32))
            n_conf += int((sa > 0.5).sum())
        progress(f"Round {rnd - 1}: {n_conf} confusing moments in the everyday-sound data", None)
        sets["neg_mined"] = np.concatenate(mined)
        net = train_net(sets, train_frames, progress, seed=rnd, frac=(0.72 + 0.08 * (rnd - 1), 0.79 + 0.08 * (rnd - 1)),
                        label=f"Training (round {rnd}/3)", acav=acav)

    # ---- how good is it?
    hours = len(test_frames) * 0.08 / 3600
    neg_scores = stream_scores(net, test_frames)
    thresholds, rate = calibrate(neg_scores, hours)
    report = {"thresholds": thresholds, "test_hours": round(hours, 2)}
    if eval_mode:
        mk_te = Maker(feats, beds, talk_te or talk_tr, seed=99)
        te_pos, _, per = positive_windows(mk_te, pos_te, 2, 0)
        sc = predict(net, te_pos)
        hard_sc = predict(net, negative_windows(mk_te, hard_te, 2, 10 ** 6, 1))
        talk_sc = predict(net, negative_windows(mk_te, talk_te, 1, 2 * 10 ** 6, 1))
        edges = np.concatenate([[0], np.cumsum(per)])
        clip_max = np.array([sc[edges[i]:edges[i + 1]].max() if per[i] else 0 for i in range(len(per))])
        for name, t in thresholds.items():
            report[f"{name}_heard"] = round(float((clip_max >= t).mean()), 3)
            report[f"{name}_false_per_hour"] = round(rate[t], 2)
            report[f"{name}_hard_negative_windows_fired"] = round(float((hard_sc >= t).mean()), 4)
            report[f"{name}_talk_windows_fired"] = round(float((talk_sc >= t).mean()), 4)
        progress("Evaluation (unseen voices): " + json.dumps(report), 1.0, state="done", report=report)
        return report

    data = export(net)
    data["meta"] = {"created": time.strftime("%Y-%m-%d %H:%M"), "real_samples": len(real_pos),
                    "background_seconds": round(sum(map(len, beds)) / SR), "thresholds": thresholds,
                    "false_alarms_per_hour": {k: round(rate[v], 2) for k, v in thresholds.items()}}
    # sanity: the exported JSON must give the same scores as torch
    check = WakeModel(data).scores(sets["pos_syn"][:64])
    diff = float(np.abs(check - predict(net, sets["pos_syn"][:64])).max())
    if diff > 1e-3:
        raise RuntimeError(f"export mismatch {diff}")
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CLASSIFIER.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, CLASSIFIER)
    report.update(data["meta"])
    progress(f"Done. Saved {CLASSIFIER.name}. False alarms per hour at normal sensitivity: "
             f"{data['meta']['false_alarms_per_hour']['normal']}", 1.0, state="done", report=report)
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--eval", action="store_true", help="hold out 2 voices and report accuracy; does not save")
    ap.add_argument("--regen", action="store_true", help="make the synthetic voice clips again")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    run(args.eval, args.regen)
    return 0


if __name__ == "__main__":
    sys.exit(main())
