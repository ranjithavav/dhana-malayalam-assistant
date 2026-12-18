""""Hey Dhana" wake word (openWakeWord-style: frozen speech features + a small classifier trained here).

Pipeline (identical in Python and in the browser, web/wakeword-worker.js):
  16 kHz int16 audio --melspectrogram.onnx--> 32 mel bands every 10 ms (transform x/10 + 2)
  76 mel frames, every 8 frames (80 ms) --embedding_model.onnx--> one 96-value embedding
  last 16 embeddings (~2 s of sound) --classifier (hey_dhana.json)--> probability of "Hey Dhana"
"""
from .. import ROOT

MODEL_DIR = ROOT / "models" / "wakeword"
DATA_DIR = ROOT / "data" / "wakeword"
CLASSIFIER = MODEL_DIR / "hey_dhana.json"
CHUNK = 1280          # 80 ms of 16 kHz audio = one embedding
WINDOW = 16           # embeddings the classifier looks at
