"""Shared, renderer-free conversion of benchmark arrays and CLI logs for the viewer."""

import base64
import csv
import json
from dataclasses import replace

import numpy as np

from .settings import CONTROL, Case

PHASES = [
    "search",
    "estimate",
    "approach",
    "descend",
    "close",
    "lift",
    "carry",
    "lower",
    "release",
    "retract",
    "return",
    "recover",
]
KEYS = [
    "t",
    *[f"q{i}" for i in range(1, 8)],
    "jaw1",
    "jaw2",
    "travel",
    "x",
    "y",
    "z",
    "qw",
    "qx",
    "qy",
    "qz",
    "tx",
    "ty",
    "tz",
    "gx",
    "gy",
    "gz",
    "mx",
    "my",
    "px",
    "py",
    "held",
    "offset",
]
OUTCOMES = {
    "sorted",
    "miss",
    "slip",
    "misplaced",
    "lost_target",
    "outside_workspace",
    "insufficient_observations",
    "unstable_lift",
}


def encode(array):
    return base64.b64encode(array.tobytes()).decode("ascii")


def millimetres(value):
    return None if value is None or value == "" else float(value) * 1000


def trajectory(suite, row, columns, phase):
    """Downsample poses, keeping control-rate transitions for the chapter labels."""
    ix = np.unique(np.r_[np.arange(0, len(phase), 5), len(phase) - 1])
    mat = np.column_stack([columns[k][ix] for k in KEYS] + [[PHASES.index(x) for x in phase[ix]]])
    changes = np.r_[0, np.flatnonzero(phase[1:] != phase[:-1]) + 1]
    return dict(
        suite=suite,
        id=row["run"],
        scene=row["condition"],
        seed=int(row["seed"]),
        v=float(row["speed"]),
        delay=int(row["delay_ms"]),
        color=row["color"],
        method=row["method"],
        result=row["outcome"],
        error=millimetres(row["close_error_m"]),
        rms=millimetres(row["servo_rmse_m"]),
        duration=float(row["cycle_s"]),
        events=[[round(float(columns["t"][i]), 2), PHASES.index(phase[i])] for i in changes],
        samples=encode(mat.astype("<f4")),
    )


def local_trials(folders):
    """Read a single matched group of CLI outputs, separate from all benchmark scores."""
    first = None
    methods = set()
    items = []
    for folder in folders:
        data = json.loads((folder / "result.json").read_text(encoding="utf-8"))
        case, score = Case(**data["case"]), data["score"]
        if case.seed >= 2**53:
            raise ValueError("The browser needs a seed below 2^53")
        if first is None:
            first = case
        if case != replace(first, method=case.method):
            raise ValueError("For comparison, all case parameters except method must match")
        if case.method in methods:
            raise ValueError("Duplicate method in comparison")
        methods.add(case.method)
        if any(
            score[k] != getattr(case, k)
            for k in ("seed", "speed", "delay_ms", "method", "noise_mm")
        ):
            raise ValueError("Case and score disagree")
        if score["outcome"] not in OUTCOMES or score["color"] != (
            "blue" if case.seed % 2 else "red"
        ):
            raise ValueError("Unexpected result or block color")

        with (folder / "trace.csv").open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        if not rows:
            raise ValueError("Empty trajectory")
        phase = np.array([r["phase"] for r in rows])
        c = {k: np.array([float(r[k] or "nan") for r in rows]) for k in KEYS}
        for name, col in c.items():
            if name not in ("mx", "my", "px", "py") and not np.isfinite(col).all():
                raise ValueError(f"Missing or invalid {name} in trajectory")
        if not np.allclose(np.arange(len(rows)) * CONTROL, c["t"], rtol=0, atol=1e-7):
            raise ValueError("Expected complete 100 Hz trajectory")
        if not np.isclose(c["t"][-1], score["cycle_s"]):
            raise ValueError("Duration mismatch between result and trace")
        closing = np.flatnonzero(phase == "close")
        error = score["close_error_m"]
        if (len(closing) == 0) != (error is None) or (
            error is not None and not np.isclose(c["offset"][closing[0]], error, atol=1e-8)
        ):
            raise ValueError("Alignment mismatch between result and trace")
        row = dict(score, run=f"run{len(items) + 1:03}", condition="local")
        item = trajectory("local", row, c, phase)
        item.update(noise=case.noise_mm, blackout=case.blackout, step=case.speed_step)
        items.append(item)
    return items
