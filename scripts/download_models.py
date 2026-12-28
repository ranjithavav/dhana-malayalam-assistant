"""Download Dhana's models into models/ (one time, needs internet).

  python scripts\\download_models.py              speech recognition + Mozhi voice
  python scripts\\download_models.py --with-onnx  also the Mozhi ONNX fallback (~164 MB)
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(encoding="utf-8")

from huggingface_hub import snapshot_download  # noqa: E402
from huggingface_hub.errors import GatedRepoError, RepositoryNotFoundError  # noqa: E402


def get(repo: str, dest: Path, **kw) -> None:
    print(f"\n== {repo} -> {dest.relative_to(ROOT)}")
    try:
        snapshot_download(repo, local_dir=dest, **kw)
        print("   done")
    except GatedRepoError:
        sys.exit(f"   {repo} is gated: open https://huggingface.co/{repo}, accept the terms, then run 'hf auth login'.")
    except RepositoryNotFoundError:
        sys.exit(f"   {repo} not found or no access. Run 'hf auth login' with a Read token.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--with-onnx", action="store_true", help="also download the Mozhi ONNX fp16 fallback")
    args = ap.parse_args()

    get("adalat-ai/ct2-whisper-medium-ml-rmft", ROOT / "models" / "asr" / "ct2-whisper-medium-ml-rmft")

    ignore = ["mlx/*", "*.mp4", "*.png", "*.jpg", "samples/*", "clone_encoders*", "onnx/model.onnx",
              "onnx/model_int8.onnx"]
    if not args.with_onnx:
        ignore.append("onnx/*")
    get("nuhmanpk/mozhi-tts-v1", ROOT / "models" / "tts" / "mozhi-tts-v1", ignore_patterns=ignore)
    get("intfloat/multilingual-e5-small", ROOT / "models" / "nlu" / "multilingual-e5-small",
        allow_patterns=["onnx/model_qint8_avx512_vnni.onnx", "onnx/tokenizer.json", "onnx/config.json"])
    # wake word: openWakeWord feature models (Apache-2.0) + negative training features (CC-BY-NC-SA-4.0, ~185 MB)
    import urllib.request
    wk = ROOT / "models" / "wakeword"
    (wk / "train").mkdir(parents=True, exist_ok=True)
    for name in ("melspectrogram.onnx", "embedding_model.onnx"):
        if not (wk / name).exists():
            print(f"\n== openWakeWord {name}")
            urllib.request.urlretrieve(
                f"https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/{name}", wk / name)
    if not (wk / "train" / "negative_features.npy").exists():
        print("\n== openWakeWord negative features (185 MB, used only to train the wake word)")
        from huggingface_hub import hf_hub_download
        f = hf_hub_download("davidscripka/openwakeword_features", "validation_set_features.npy", repo_type="dataset")
        import shutil
        shutil.copyfile(f, wk / "train" / "negative_features.npy")
    print("\n== more everyday-sound features for wake word training (~615 MB)")
    import runpy
    runpy.run_path(str(ROOT / "scripts" / "download_wakeword_negatives.py"), run_name="__main__")
    print("\nAll models downloaded. Dhana now runs fully offline.")
    if not (wk / "hey_dhana.json").exists():
        print("Next: train the wake word once:  python -m dhana.wakeword.train")
