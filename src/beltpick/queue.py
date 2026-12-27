"""Run a four-item queue with one camera outage and a continuous arm state."""

import argparse
from pathlib import Path

from .benchmark import write_csv
from .engine import Lab
from .settings import Case


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("runs/queue"))
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    scenarios = [
        Case(4000, 0.10, 200),
        Case(4001, 0.10, 100, blackout=(0.84, 1.56)),
        Case(4003, 0.06, 100),
        Case(4004, 0.03, 0),
    ]
    summaries = []
    with Lab() as lab:
        for i, (r, rows, camera) in enumerate(lab.sequence(scenarios), start=1):
            result = dict(item=i, world_time_s=round(lab.d.time, 3), **r)
            summaries.append(result)
            write_csv(a.out / f"item{i}.csv", rows)
            write_csv(a.out / f"item{i}_camera.csv", camera)
            print(f"{i}: {r['color']} | {r['outcome']} | world time {lab.d.time:.2f} s")
    write_csv(a.out / "queue.csv", summaries)


if __name__ == "__main__":
    main()
