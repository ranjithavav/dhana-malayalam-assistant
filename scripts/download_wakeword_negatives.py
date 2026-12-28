"""Download part of openWakeWord's 2,000-hour negative feature set (ACAV100M, CC-BY-NC-SA-4.0) for wake word training.
Only 8 slices spread over the 17 GB file are fetched (HTTP range requests): 200,000 windows ~ 71 hours, ~615 MB."""
import sys
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
URL = ("https://huggingface.co/datasets/davidscripka/openwakeword_features/resolve/main/"
       "openwakeword_features_ACAV100M_2000_hrs_16bit.npy")
OUT = ROOT / "models" / "wakeword" / "train" / "acav_features.npy"
TOTAL, ROW, HEADER = 5_625_000, 16 * 96 * 2, 128
SLICES, PER = 8, 25_000


def main() -> int:
    if OUT.exists():
        print("already downloaded:", OUT)
        return 0
    out = np.lib.format.open_memmap(OUT.with_suffix(".part.npy"), mode="w+", dtype=np.float16, shape=(SLICES * PER, 16, 96))
    for i in range(SLICES):
        start = (TOTAL - PER) * i // (SLICES - 1)
        a, b = HEADER + start * ROW, HEADER + (start + PER) * ROW - 1
        req = urllib.request.Request(URL, headers={"Range": f"bytes={a}-{b}"})
        with urllib.request.urlopen(req, timeout=120) as r:
            data = r.read()
        if len(data) != PER * ROW:
            sys.exit(f"slice {i}: got {len(data)} bytes, expected {PER * ROW}")
        out[i * PER:(i + 1) * PER] = np.frombuffer(data, np.float16).reshape(PER, 16, 96)
        print(f"slice {i + 1}/{SLICES} done", flush=True)
    out.flush()
    del out
    OUT.with_suffix(".part.npy").replace(OUT)
    print("saved", OUT)
    return 0


if __name__ == "__main__":
    rc = main()
    if rc:
        sys.exit(rc)
