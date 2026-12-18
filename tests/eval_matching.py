"""Measure how well Dhana picks the right skill (and refuses what it cannot do).

  .venv\\Scripts\\python.exe tests\\eval_matching.py          summary + mistakes
  .venv\\Scripts\\python.exe tests\\eval_matching.py -v       every case
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

import yaml  # noqa: E402

from dhana.config import load_config  # noqa: E402
from dhana.nlu.matcher import Matcher  # noqa: E402
from dhana.nlu.normalize import normalize, strip_name  # noqa: E402
from dhana.skills.loader import SkillRegistry  # noqa: E402


def main(verbose: bool) -> int:
    cfg = load_config()
    matcher = Matcher(cfg)
    reg = SkillRegistry(ROOT / "skills", on_change=matcher.build)
    reg.refresh(force=True)
    if "--plain" not in sys.argv:
        from dhana.nlu.embed import Embedder
        from dhana.nlu.translit import Transliterator
        matcher.attach(Transliterator(), Embedder() if cfg["matching"].get("use_embeddings", True) else None)
    cases = yaml.safe_load((ROOT / "tests" / "matching_cases.yaml").read_text(encoding="utf-8"))["cases"]

    ok = wrong = missed = false_pos = 0
    times = []
    for c in cases:
        text = strip_name(normalize(c["q"]))
        t = time.perf_counter()
        m = matcher.match(text)
        times.append((time.perf_counter() - t) * 1000)
        got = m.skill_id if m.accepted else None
        exp = c["expect"]
        good = got == exp
        if good:
            ok += 1
        elif exp is None:
            false_pos += 1
        elif got is None:
            missed += 1
        else:
            wrong += 1
        if verbose or not good:
            mark = "OK " if good else "XX "
            print(f"{mark}{c['q']:42} expect={str(exp):12} got={str(got):12} "
                  f"best={m.skill_id} {m.score:.2f} {m.method} | {m.detail}")
    n = len(cases)
    pos = sum(1 for c in cases if c["expect"])
    print(f"\n{ok}/{n} correct  |  understood {pos - missed - wrong}/{pos} questions  |  "
          f"wrong skill {wrong}  |  guessed on {false_pos}/{n - pos} it should refuse  |  "
          f"avg {sum(times) / n:.1f} ms, max {max(times):.0f} ms")
    return 0 if wrong == 0 and false_pos == 0 else 1


if __name__ == "__main__":
    sys.exit(main("-v" in sys.argv))
