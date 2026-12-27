"""Regenerate the paper figures and method-level table from the supplied NPZ and CSV files."""

import argparse
from collections import defaultdict
from pathlib import Path
from statistics import fmean

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from beltpick.benchmark import write_csv
from beltpick.cell import build_cell, mj
from beltpick.evidence import columns, read_summary, verify
from beltpick.motion import Arm, dls
from beltpick.study import DELAYS, SPEEDS, SUITES
from beltpick.vision import Tracker

INK = "#142c42"
DIM = "#52677b"
LIGHT = "#e0e7ec"
GREEN = "#007b6b"
BLUE = "#385fb5"
RED = "#c35836"
GOLD = "#bb7618"
C = {"snapshot": "#859aab", "feedback": BLUE, "predict": GREEN, "no_lead": RED, "no_ff": GOLD}
NAMES = {
    "snapshot": "Snapshot",
    "feedback": "Feedback",
    "predict": "Predictive",
    "no_lead": "No time projection",
    "no_ff": "No feedforward",
}
plt.rcParams.update(
    {
        "axes.edgecolor": LIGHT,
        "axes.spines.right": False,
        "axes.spines.top": False,
        "axes.titleweight": "bold",
        "axes.titlesize": 12,
        "axes.titlepad": 13,
        "text.color": INK,
        "axes.labelcolor": DIM,
        "xtick.color": DIM,
        "ytick.color": DIM,
        "legend.frameon": False,
        "font.size": 10,
        "axes.axisbelow": True,
        "grid.color": LIGHT,
        "grid.linewidth": 0.7,
    }
)


def page(title, subtitle, n=2):
    fig, axes = plt.subplots(2, n, figsize=(12, 8.2))
    fig.subplots_adjust(left=0.09, right=0.962, top=0.79, bottom=0.085, wspace=0.32, hspace=0.58)
    fig.text(0.055, 0.912, title, weight="bold", fontsize=20)
    fig.text(0.055, 0.858, subtitle, color=DIM, fontsize=11)
    for ax in axes.ravel():
        ax.grid(axis="y")
    return fig, axes.ravel()


def export(fig, folder, name):
    fig.savefig(folder / (name + ".png"), dpi=155)
    plt.close(fig)


def avg(rows, key, mul=1):
    vals = [float(r[key]) * mul for r in rows if r[key] != ""]
    return fmean(vals) if vals else None


def aggregate(data, folder):
    rows = []
    for suite in SUITES:
        groups = defaultdict(list)
        for case in data[suite]:
            groups[case["method"], case["condition"]].append(case)
        for (method, cond), items in groups.items():
            rows.append(
                dict(
                    suite=suite,
                    method=method,
                    condition=cond,
                    n=len(items),
                    picked=sum(int(r["grasp"]) for r in items),
                    sorted=sum(int(r["sorted"]) for r in items),
                    close_mm=avg(items, "close_error_m", 1000),
                    mean_rmse_mm=avg(items, "servo_rmse_m", 1000),
                    raw_vision_mm=avg(items, "raw_vision_rmse_m", 1000),
                    latency_mm=avg(items, "latency_rmse_m", 1000),
                    extrapolated_mm=avg(items, "kf_rmse_m", 1000),
                    cycle_s=avg(items, "cycle_s"),
                    mean_peak_qdot=avg(items, "peak_qdot"),
                    mean_peak_qacc=avg(items, "peak_qacc"),
                    mean_tv=avg(items, "qdot_tv"),
                )
            )
    write_csv(folder / "summary.csv", rows)


def comparison(data, folder):
    all_rows = data["main"] + data["ablation"]
    methods = {m: [r for r in all_rows if r["method"] == m] for m in C}
    fig, axes = page(
        "How well does the arm track a moving block?",
        "90 matched scenes per method   /   40 mm cube   /   1 mm noise per axis after RGB detection",
    )
    ax = axes[0]
    vals = [sum(int(r["sorted"]) for r in rows) for rows in methods.values()]
    bars = ax.barh(list(NAMES.values()), vals, color=list(C.values()), height=0.59)
    ax.set_xlim(0, 106)
    ax.set_xticks([0, 30, 60, 90])
    ax.bar_label(bars, padding=5)
    ax.invert_yaxis()
    ax.grid(False)
    ax.set_title("01   Completed sorts out of 90", loc="left")
    ax.set_position([0.178, 0.53, 0.29, 0.245])
    ax = axes[1]
    ax.set_title("02   Mean XY error at start of closure", loc="left")
    x = np.arange(3)
    for idx, m in enumerate(("feedback", "no_lead", "no_ff", "predict")):
        vals = [
            avg([r for r in methods[m] if int(r["delay_ms"]) == delay], "close_error_m", 1000)
            for delay in DELAYS
        ]
        ax.bar(x + (idx - 1.5) * 0.195, vals, width=0.18, color=C[m], label=NAMES[m])
    ax.set_xticks(x, ["0 ms", "100 ms", "200 ms"])
    ax.set(ylabel="Horizontal distance (mm)", ylim=(0, 28))
    ax.legend(fontsize=8, ncol=2, loc="upper left")
    for ax, method, part in zip(axes[2:], ("feedback", "predict"), ("03", "04"), strict=True):
        grid = np.array(
            [
                [
                    sum(
                        int(r["sorted"])
                        for r in methods[method]
                        if int(r["delay_ms"]) == delay and float(r["speed"]) == speed
                    )
                    for delay in DELAYS
                ]
                for speed in SPEEDS
            ]
        )
        ax.grid(False)
        ax.imshow(grid, vmin=0, vmax=12, aspect="auto", cmap="BuGn")
        for (i, j), cell in np.ndenumerate(grid):
            ax.text(
                j,
                i,
                f"{cell} / 10",
                color="white" if cell > 6 else INK,
                ha="center",
                va="center",
                weight="bold",
            )
        ax.set_xticks(x, [f"{d} ms" for d in DELAYS])
        ax.set_yticks(x, [f"{v:.2f}" for v in SPEEDS])
        ax.set_xlabel("Delivery delay")
        ax.set_ylabel("Belt speed (m/s)")
        ax.set_title(f"{part}   {NAMES[method]}   /   successful sorts", loc="left")
    export(fig, folder, "strategy")


def find(rows, seed, mode="predict", condition="nominal"):
    return next(
        r["run"]
        for r in rows
        if int(r["seed"]) == seed and r["method"] == mode and r["condition"] == condition
    )


def trace_plots(data, root, folder):
    fig, a = page(
        "The same object, three different control decisions",
        "Seed 1220   /   0.10 m/s   /   200 ms delay   /   command to close at 1.75 s",
    )
    with np.load(root / "main.npz") as npz:
        for mode in ("snapshot", "feedback", "predict"):
            c = columns(npz, find(data["main"], 1220, mode))
            t = c["t"]
            a[0].plot(t, 1000 * c["ty"], color=C[mode], lw=2, label=NAMES[mode])
            a[1].plot(t, 1000 * c["offset"], color=C[mode], lw=2)
    a[0].plot(t, 1000 * c["y"], color=INK, ls="--", lw=1.4, label="Object (predictive)")
    a[0].legend(fontsize=8, ncol=2, loc="upper left")
    for ax in a[:2]:
        ax.axvline(1.75, color=RED, lw=1, ls=":")
        ax.set(xlim=(0, 1.95), xlabel="Time (s)")
    a[0].set_ylabel("Along-belt position (mm)")
    a[0].set_ylim(-188, 100)
    a[0].set_title("01   Gripper centre and object", loc="left")
    a[1].set_title("02   Horizontal alignment", loc="left")
    a[1].set_ylabel("Gripper–object distance (mm)")
    a[1].set_ylim(-4, 170)
    a[2].set_title("03   Contact and lift   /   predictive", loc="left")
    a[2].plot(t, 1000 * c["z"], color=GREEN, lw=2, label="Block centre height")
    a[2].plot(t, 1000 * c["gap"], color=BLUE, label="Jaw gap")
    a[2].fill_between(t, 0, 305, where=c["held"] > 0.5, color=GREEN, alpha=0.09, label="Both pads")
    a[2].legend(fontsize=8, ncol=3, loc="upper right")
    a[2].set(xlabel="Time (s)", ylabel="mm", ylim=(0, 340), xlim=(0, 7.35))
    a[3].set_title("04   Joint rates   /   predictive", loc="left")
    for i in range(1, 8):
        a[3].plot(t, c[f"qd{i}"], label=f"J{i}", lw=1.1)
    a[3].set(xlabel="Time (s)", ylabel="rad/s", ylim=(-2.6, 3.3), xlim=(0, 7.35))
    a[3].legend(ncol=7, fontsize=7, handlelength=0.9, columnspacing=0.9)
    export(fig, folder, "trace")


def predictions(data, root, folder):
    estimates = []
    with np.load(root / "main.npz") as npz:
        for row in data["main"]:
            if row["method"] != "predict":
                continue
            c = columns(npz, row["run"], True)
            kf = Tracker()
            for i, t in enumerate(c["t"]):
                if not c["detected"][i] or t >= 1.2 - 1e-6:
                    continue
                p = np.array([c["x"][i], c["y"][i]])
                kf.update(t, p)
                if t < 0.5 - 1e-6:
                    continue
                trail = np.array([c["x"][i - 4 : i + 1], c["y"][i - 4 : i + 1]])
                for horizon in (0, 3, 6, 9):
                    j = i + horizon
                    truth = np.array([c["true_x"][j], c["true_y"][j]])
                    for name, out in (
                        ("Hold", p),
                        ("Average", np.nanmean(trail, axis=1)),
                        ("Filter", kf.x[:2]),
                        ("Predict", kf.at(c["t"][j])),
                    ):
                        estimates.append((name, horizon, np.linalg.norm(truth - out) * 1000))
    curves = {}
    for name in ("Hold", "Average", "Filter", "Predict"):
        curves[name] = [
            np.sqrt(fmean(error**2 for n, h, error in estimates if n == name and h == horizon))
            for horizon in (0, 3, 6, 9)
        ]
    write_csv(
        folder / "forecast.csv",
        [
            dict(horizon_ms=ms, **{k: v[i] for k, v in curves.items()})
            for i, ms in enumerate((0, 100, 200, 300))
        ],
    )
    fig, a = page(
        "Where the constant-velocity model helps, and where it breaks",
        "Forecast error on nominal RGB tracks   /   separate stress tests with 10 scenes each",
    )
    for (label, vals), color in zip(curves.items(), [DIM, RED, BLUE, GREEN], strict=True):
        a[0].plot([0, 100, 200, 300], vals, "o-", color=color, lw=2, label=label)
    a[0].set(xlabel="Future horizon (ms)", ylabel="Pooled XY RMSE (mm)", xticks=[0, 100, 200, 300])
    a[0].set_title(
        "01   Hold, five-frame average, Kalman filter, forecast", fontsize=11, loc="left"
    )
    a[0].legend(fontsize=8)
    with np.load(root / "stress.npz") as npz:
        for ax, seed, cond, title in (
            (a[1], 3003, "late_braking", "02   Late stop   /   missed grasp"),
            (a[2], 3000, "short_occlusion", "03   Short outage   /   successful sort"),
            (a[3], 3000, "long_occlusion", "04   Long outage   /   approach aborted"),
        ):
            r = columns(npz, find(data["stress"], seed, condition=cond))
            t = r["t"]
            if cond == "late_braking":
                ax.axvspan(1.43, 1.63, color=RED, alpha=0.13)
                ax.set_xlim(1.15, 1.81)
            else:
                ax.axvspan(0.84, 1.06 if cond == "short_occlusion" else 1.56, color=RED, alpha=0.13)
                ax.set_xlim(0.5, 1.75)
            for field, name, color in (
                ("y", "Object", INK),
                ("ty", "Gripper", BLUE),
                ("py", "Extrapolation", GREEN),
            ):
                ax.plot(
                    t,
                    r[field] * 1000,
                    label=name,
                    lw=1.8,
                    color=color,
                    ls="--" if field == "py" else "-",
                )
            ax.set_title(title, loc="left")
            ax.set(xlabel="Time (s)", ylabel="Along-belt position (mm)")
            visible = (t >= ax.get_xlim()[0]) & (t <= ax.get_xlim()[1])
            y = np.concatenate([r[k][visible] for k in ("y", "ty", "py")]) * 1000
            ax.set_ylim(y.min() - 8, y.max() + (y.max() - y.min()) * 0.3 + 4)
            ax.legend(fontsize=8, ncol=3, loc="upper left")
    export(fig, folder, "robustness")


def singularity(folder):
    model = build_cell()
    arm = Arm(model)
    d = mj.MjData(model)
    rows = []
    desired = np.array([0.0, 0.0, 0.05, 0.0, 0.0, 0.0])
    for q4 in np.linspace(-0.8, -0.12, 137):
        d.qpos[:7] = [0, -0.25, 0, q4, 0, 1.5, 0]
        mj.mj_forward(model, d)
        J = arm.jacobian(d)
        sigma = np.linalg.svd(J, compute_uv=False)[-1]
        for damp in (0.0, 0.01, 0.025, 0.05):
            u = dls(J, desired, damp) if damp else np.linalg.pinv(J) @ desired
            rows.append(
                dict(
                    elbow_rad=q4,
                    lambda_dls=damp,
                    sigma_min=sigma,
                    rate_norm=np.linalg.norm(u),
                    linear_residual_mm_s=1000 * np.linalg.norm((J @ u - desired)[:3]),
                )
            )
    write_csv(folder / "jacobian.csv", rows)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.25))
    fig.subplots_adjust(left=0.08, right=0.97, bottom=0.17, top=0.7, wspace=0.28)
    fig.text(0.055, 0.88, "Damping near a singular pose", weight="bold", fontsize=18)
    fig.text(
        0.055,
        0.795,
        "Kinematic probe only   /   commanded vertical speed 50 mm/s   /   no rate clipping",
        color=DIM,
    )
    for damp, color in zip((0.0, 0.01, 0.025, 0.05), (RED, GOLD, GREEN, BLUE), strict=True):
        group = [r for r in rows if r["lambda_dls"] == damp]
        for ax, key in zip(axes, ("rate_norm", "linear_residual_mm_s"), strict=True):
            ax.plot(
                [r["elbow_rad"] for r in group],
                [r[key] for r in group],
                label=f"DLS {damp}" if damp else "Pseudoinverse",
                color=color,
            )
            ax.grid(True)
            ax.set_xlabel("Joint 4 (rad)")
    axes[0].set_yscale("log")
    axes[0].set_ylabel("Joint-rate norm (rad/s)")
    axes[1].set_ylabel("Translation residual (mm/s)")
    axes[1].legend(fontsize=8)
    export(fig, folder, "jacobian")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("results"))
    parser.add_argument("--out", type=Path, default=Path("media"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    data = {}
    for suite in SUITES:
        verify(args.results, suite)
        data[suite] = read_summary(args.results, suite)
    aggregate(data, args.out)
    comparison(data, args.out)
    trace_plots(data, args.results, args.out)
    predictions(data, args.results, args.out)
    singularity(args.out)


if __name__ == "__main__":
    main()
