"""Run one case and write auditable, full-precision CSV files."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .benchmark import write_csv
from .engine import Lab
from .settings import STRATEGIES, Case


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--method", default="predict", choices=(*STRATEGIES, "no_lead", "no_ff"))
    p.add_argument("--speed", type=float, default=0.10, help="initial belt velocity in m/s")
    p.add_argument("--delay-ms", type=int, default=200, help="camera delivery delay")
    p.add_argument("--seed", type=int, default=1220, help="even = red, odd = blue")
    p.add_argument(
        "--noise-mm", type=float, default=1.0, help="post-detection standard deviation per axis"
    )
    p.add_argument("--blackout", nargs=2, type=float, metavar=("START_S", "END_S"))
    p.add_argument("--speed-step", nargs=2, type=float, metavar=("TIME_S", "M_PER_S"))
    p.add_argument("--out", type=Path, default=Path("runs") / "trial")
    a = p.parse_args()
    case = Case(
        seed=a.seed,
        speed=a.speed,
        delay_ms=a.delay_ms,
        method=a.method,
        noise_mm=a.noise_mm,
        blackout=tuple(a.blackout) if a.blackout else None,
        speed_step=tuple(a.speed_step) if a.speed_step else None,
    )
    a.out.mkdir(parents=True, exist_ok=True)
    with Lab() as lab:
        result, rows, frames = lab.run(case)
    write_csv(a.out / "trace.csv", rows)
    write_csv(a.out / "camera.csv", frames)
    data = json.dumps({"case": asdict(case), "score": result}, indent=2, allow_nan=False)
    (a.out / "result.json").write_text(data + "\n", encoding="utf-8")
    print(data)


if __name__ == "__main__":
    main()
