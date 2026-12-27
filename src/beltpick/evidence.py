"""Replay stored measurements with NumPy. This module needs no renderer or simulator."""

import argparse
import csv
import json
from dataclasses import asdict
from itertools import groupby
from pathlib import Path

import numpy as np

from .settings import BIN_HALF, BINS, CONTROL, DECK, DT, FLOOR, FPS, HALF, STANDBY
from .study import SUITES, design


def read_summary(folder, suite):
    with (folder / f"{suite}.csv").open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def columns(bundle, key, frames=False):
    names = bundle["frame_keys" if frames else "keys"]
    data = bundle[key + "_camera" if frames else key]
    if data.shape[0] != len(names):
        raise ValueError("Incomplete trace")
    return dict(zip(names, data.astype(float), strict=True))


def rms(xs):
    return np.sqrt(np.nanmean(xs**2)) if np.any(np.isfinite(xs)) else None


def check(value, context):
    if not value:
        raise ValueError(f"Verification failed: {context}")


def verify(folder, suite):
    summary = read_summary(folder, suite)
    plan = json.loads((folder / f"{suite}.json").read_text(encoding="utf-8"))["cases"]
    expected = list(design(suite))
    check(len(plan) == len(summary) == len(expected), "wrong number of trials")
    matched = {}
    with np.load(folder / f"{suite}.npz", allow_pickle=False) as bundle:
        check(len(bundle.files) == 2 + 3 * len(summary), "unexpected archive members")
        for i, (line, scene, (condition, case)) in enumerate(
            zip(summary, plan, expected, strict=True)
        ):
            key = f"run{i:03}"
            actual = "red" if case.seed % 2 == 0 else "blue"
            check(
                scene
                == {"run": key, "condition": condition, **json.loads(json.dumps(asdict(case)))},
                key + " config",
            )
            for k, v in dict(
                run=key, condition=condition, method=case.method, color=actual
            ).items():
                check(line[k] == v, key + " " + k)
            for k in ("seed", "speed", "noise_mm", "delay_ms"):
                check(float(line[k]) == getattr(case, k), key + " " + k)
            c = columns(bundle, key, True)
            a = columns(bundle, key)
            phase = bundle[key + "_phase"]
            t = np.arange(len(phase)) * CONTROL
            check(len(t) >= 100 and len(a["t"]) == len(t), key + " length")
            np.testing.assert_allclose(t, a["t"], atol=1e-6)
            np.testing.assert_allclose(c["t"], np.rint(np.arange(53) / FPS / DT) * DT, atol=1e-6)
            init = a["x"][0], a["y"][0]
            check(init == matched.setdefault(case.seed, init), key + " unpaired state")
            check(np.all((a["held"] == 0) | (a["held"] == 1)), key + " contact")
            check(np.min(a["margin"]) > 0, key + " position limits")
            rates = np.array([a[f"qd{j}"] for j in range(1, 8)])
            ref = np.array([a[f"ref{j}"] for j in range(1, 8)])
            limit = np.array([1.9] * 4 + [2.2] * 3)[:, None]
            check(np.all(np.abs(ref) <= limit + 1e-6), key + " rate limits")
            np.testing.assert_allclose(np.max(abs(rates), axis=0), a["max_rate"], atol=1e-6)
            np.testing.assert_allclose(
                np.sum(abs(np.diff(rates, axis=1)), axis=0), a["rate_change"][1:], atol=2e-6
            )
            np.testing.assert_allclose(a["jaw1"] + a["jaw2"], a["gap"], atol=1e-6)
            np.testing.assert_allclose(
                sum(a[k] ** 2 for k in ("qw", "qx", "qy", "qz")), 1.0, atol=1e-6
            )
            check(np.all(np.isfinite(a["block_speed"])), key + " block speed")
            dist = np.hypot(a["tx"] - a["x"], a["ty"] - a["y"])
            np.testing.assert_allclose(a["offset"], dist, atol=1e-6)
            offset = np.sqrt(sum((a["t" + k] - a["g" + k]) ** 2 for k in "xyz"))
            np.testing.assert_allclose(a["tcp_error"], offset, atol=1e-6)
            detected = c["detected"] > 0
            check(np.array_equal(detected, np.isfinite(c["x"] + c["y"])), key + " camera validity")
            vision_dist = np.hypot(c["x"] - c["true_x"], c["y"] - c["true_y"])
            np.testing.assert_allclose(c["measurement_error"], vision_dist, atol=1e-6)
            exposure = c["t"][detected]
            arrival = exposure + round(case.delay_ms / (DT * 1000)) * DT
            idx = np.searchsorted(arrival, t + 1e-6, side="right") - 1
            known = idx >= 0
            check(not np.any(np.isfinite(a["image_t"][~known])), key + " future image")
            np.testing.assert_allclose(a["image_t"][known], exposure[idx[known]], atol=1e-6)
            for dim in ("x", "y"):
                np.testing.assert_allclose(
                    a["m" + dim][known], c[dim][detected][idx[known]], atol=1e-6
                )
            # Independently reconstruct physical outcomes from contact flags, box
            # extents, heights and speeds. No success flag from the controller.
            above = (a["held"] > 0) & (a["z"] >= DECK + HALF + 0.05)
            longest = max((len(list(g)) for flag, g in groupby(above) if flag), default=0)
            grasp = longest * CONTROL >= 0.5
            bin_x, bin_y = BINS[actual]
            in_bin = (
                (abs(a["x"] - bin_x) + a["ex"] <= BIN_HALF)
                & (abs(a["y"] - bin_y) + a["ey"] <= BIN_HALF)
                & (abs(a["z"] - FLOOR - a["ez"]) < 0.003)
                & (a["held"] == 0)
                & (a["block_speed"] < 0.02)
            )
            done = grasp and in_bin[-50:].all() and "release" in phase and line["chosen"] == actual
            check(
                grasp == bool(int(line["grasp"])) and done == bool(int(line["sorted"])),
                key + " outcome",
            )
            check(done == (line["outcome"] == "sorted"), key + " reason")
            close = np.flatnonzero(phase == "close")
            if len(close):
                check(close[0] == 175, key + " close time")
            track = np.isin(phase, ("approach", "descend"))
            see = (c["t"] < 1.2 - 1e-6) & detected
            stale = np.hypot(a["mx"] - a["x"], a["my"] - a["y"])
            kf = np.hypot(a["px"] - a["x"], a["py"] - a["y"])
            metrics = dict(
                elevated_s=longest * CONTROL,
                cycle_s=t[-1],
                raw_vision_rmse_m=rms(c["raw_error"][see]),
                measurement_rmse_m=rms(vision_dist[see]),
                latency_rmse_m=rms(stale[50:120]),
                kf_rmse_m=rms(kf[50:120]),
                servo_rmse_m=rms(offset[track]),
                close_error_m=dist[close[0]] if len(close) else None,
                peak_qdot=a["max_rate"].max(),
                peak_qacc=a["max_accel"].max(),
                qdot_tv=a["rate_change"].sum(),
                joint_margin_rad=a["margin"].min(),
                returns_home_m=np.linalg.norm(
                    [a["t" + axis][-1] - p for axis, p in zip("xyz", STANDBY, strict=True)]
                ),
            )
            for k, v in metrics.items():
                if v is None:
                    check(line[k] == "", key + " " + k)
                else:
                    check(np.isclose(float(line[k]), v, atol=1e-6, rtol=1e-6), key + " " + k)
    print(f"{suite}: verified {len(summary)} episodes / {len(matched)} paired seeds")
    return matched


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=Path("results"))
    parser.add_argument("--suite", choices=("all", "smoke", *SUITES), default="all")
    args = parser.parse_args()
    if args.suite == "all":
        paired = {name: verify(args.folder, name) for name in SUITES}
        check(paired["main"] == paired["ablation"], "ablation pairing")
    else:
        verify(args.folder, args.suite)


if __name__ == "__main__":
    main()
