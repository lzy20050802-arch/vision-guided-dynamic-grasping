"""Run the planned study and preserve every failure and measurement in a portable archive."""

import argparse
import csv
import json
import platform
import time
from dataclasses import asdict
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import cv2
import mujoco
import numpy as np

from .engine import Lab
from .study import SUITES, design


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def pack(records, keys):
    # Columns are contiguous. Store float32 for analysis, not for simulation.
    return np.asarray([[r[k] for r in records] for k in keys], dtype="<f4")


def add_array(archive, name, data):
    buf = BytesIO()
    np.save(buf, data, allow_pickle=False)
    archive.writestr(name + ".npy", buf.getvalue())


def execute(lab, suite, out):
    cases = list(design(suite))
    results = []
    temp = out / (suite + ".npz.tmp")
    start = time.perf_counter()
    plan = []
    with ZipFile(temp, "w", compression=ZIP_DEFLATED, compresslevel=5) as archive:
        for i, (condition, case) in enumerate(cases):
            metrics, rows, frames = lab.run(case)
            key = f"run{i:03}"
            results.append(dict(run=key, condition=condition, **metrics))
            plan.append({"run": key, "condition": condition, **asdict(case)})
            if i == 0:
                keys = [k for k in rows[0] if k != "phase"]
                frame_keys = list(frames[0])
                add_array(archive, "keys", np.array(keys))
                add_array(archive, "frame_keys", np.array(frame_keys))
            add_array(archive, key, pack(rows, keys))
            add_array(archive, key + "_phase", np.array([r["phase"] for r in rows], dtype="U12"))
            add_array(archive, key + "_camera", pack(frames, frame_keys))
            if i % 20 == 0 or i + 1 == len(cases):
                print(
                    f"{suite}  {i + 1}/{len(cases)}  elapsed {time.perf_counter() - start:.1f}s",
                    flush=True,
                )
    temp.replace(out / (suite + ".npz"))
    write_csv(out / (suite + ".csv"), results)
    meta = dict(
        runtime={
            "python": platform.python_version(),
            "mujoco": mujoco.__version__,
            "opencv": cv2.__version__,
            "numpy": np.__version__,
        },
        cases=plan,
    )
    (out / (suite + ".json")).write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("smoke", "all", *SUITES), default="smoke")
    parser.add_argument("--out", type=Path, default=Path("runs"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with Lab() as lab:
        for suite in SUITES if args.suite == "all" else [args.suite]:
            execute(lab, suite, args.out)


if __name__ == "__main__":
    main()
