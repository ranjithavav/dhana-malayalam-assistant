#!/usr/bin/env bash
# Start Dhana on Linux:  ./start.sh   (Ctrl+C stops it)
cd "$(dirname "$0")" || exit 1
PY=.venv/bin/python
if [ ! -x "$PY" ]; then
  echo "Python environment not found. Follow the Linux setup steps in README.md first."
  exit 1
fi
# Speech recognition (CTranslate2) needs the CUDA libraries that came with PyTorch; show it where they are.
NV_LIBS=$("$PY" - <<'PYEOF' 2>/dev/null
import importlib, os
dirs = []
for mod in ("nvidia.cublas.lib", "nvidia.cudnn.lib", "nvidia.cuda_runtime.lib"):
    try:
        dirs += list(importlib.import_module(mod).__path__)
    except ImportError:
        pass
print(os.pathsep.join(dirs))
PYEOF
)
if [ -n "$NV_LIBS" ]; then
  export LD_LIBRARY_PATH="$NV_LIBS${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
export PYTHONIOENCODING=utf-8
exec "$PY" -m dhana "$@"
