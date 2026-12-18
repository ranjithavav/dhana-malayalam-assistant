"""Pre-make audio for every fixed answer (both voices) so they play instantly.

  python scripts\\build_voice_cache.py            Thara + Arjun at normal speed
  python scripts\\build_voice_cache.py --speed 1.1
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
os.environ.setdefault("HF_HUB_OFFLINE", "1")

from dhana.config import load_config  # noqa: E402
from dhana.skills.loader import SkillRegistry  # noqa: E402
from dhana.tts.engine import VOICES, TTSEngine  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--speed", type=float, default=1.0)
    args = ap.parse_args()

    cfg = load_config()
    reg = SkillRegistry(ROOT / "skills")
    reg.refresh(force=True)
    texts = set(cfg["assistant"]["not_understood"]) | set(cfg["assistant"]["listening"])
    texts.add("ഒന്നും കേട്ടില്ല. ഒന്നുകൂടി പറയാമോ?")
    for s in reg.skills.values():
        if s.enabled and not s.handler:  # script answers change every time; they are made on demand
            texts.update(s.responses)

    tts = TTSEngine(device=cfg["voice"]["device"])
    tts.load()
    if not tts.ready:
        sys.exit(f"Voice failed to load: {tts.error}")
    made = 0
    for voice in VOICES:
        for t in sorted(texts):
            made += tts.prebuild(t, voice, args.speed)
    print(f"Done: {len(texts)} answers x {len(VOICES)} voices, {made} new audio files.")
