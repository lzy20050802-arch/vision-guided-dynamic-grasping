"""Lockstep simulation, timestamped RGB measurements, and independent outcome scoring."""

from collections import deque
from dataclasses import replace
from itertools import groupby

import cv2
import mujoco as mj
import numpy as np

from .cell import build_cell, reset
from .motion import Arm
from .policy import CLOSE, DESCEND, FINISH, LOCK, Policy
from .settings import BIN_HALF, BINS, CONTROL, DECK, DT, FLOOR, FPS, HALF, HEIGHT, STANDBY, WIDTH
from .vision import Detector, Tracker


def longest_run(flags):
    return max((sum(1 for _ in g) for flag, g in groupby(flags) if flag), default=0)


def rms(values):
    return float(np.sqrt(np.mean(np.square(values)))) if len(values) else None


def norm2(x):
    return float(np.linalg.norm(x))


def summarize(case, actual, policy, trace, frames):
    valid = [r for r in trace if LOCK <= r["t"] < DESCEND]
    track = [r for r in trace if r["phase"] in ("approach", "descend")]
    approach = [r["tcp_error"] for r in track]
    closing = next((r for r in trace if r["phase"] == "close"), None)
    elevated = longest_run(r["held"] and r["z"] >= DECK + HALF + 0.05 for r in trace)
    grasp = elevated * CONTROL >= 0.5
    x, y = BINS[actual]
    stable = all(
        abs(r["x"] - x) + r["ex"] <= BIN_HALF
        and abs(r["y"] - y) + r["ey"] <= BIN_HALF
        and abs(r["z"] - FLOOR - r["ez"]) < 0.003
        and r["block_speed"] < 0.02
        and not r["held"]
        for r in trace[-50:]
    )
    sorted_ok = grasp and stable and not policy.failed and policy.chosen == actual
    reason = (
        "sorted" if sorted_ok else policy.failed or ("unstable_lift" if not grasp else "misplaced")
    )
    quality = [r for r in frames if r["t"] < DESCEND and r["detected"]]
    return dict(
        seed=case.seed,
        speed=case.speed,
        delay_ms=case.delay_ms,
        method=case.method,
        noise_mm=case.noise_mm,
        color=actual,
        chosen=policy.chosen or "none",
        grasp=int(grasp),
        sorted=int(sorted_ok),
        outcome=reason,
        elevated_s=elevated * CONTROL,
        cycle_s=trace[-1]["t"],
        raw_vision_rmse_m=rms([r["raw_error"] for r in quality]),
        measurement_rmse_m=rms([r["measurement_error"] for r in quality]),
        latency_rmse_m=rms([r["stale_error"] for r in valid if r["stale_error"] is not None]),
        kf_rmse_m=rms([r["kf_error"] for r in valid if r["kf_error"] is not None]),
        servo_rmse_m=rms(approach),
        close_error_m=closing["offset"] if closing else None,
        peak_qdot=max(r["max_rate"] for r in trace),
        peak_qacc=max(r["max_accel"] for r in trace),
        qdot_tv=sum(r["rate_change"] for r in trace),
        joint_margin_rad=min(r["margin"] for r in trace),
        returns_home_m=trace[-1]["home_error"],
    )


class Lab:
    """Reuse one renderer and model across sequential episodes; all mutable states reset."""

    def __init__(self):
        cv2.setNumThreads(1)
        self.model = build_cell()
        self.arm = Arm(self.model)
        self.d = mj.MjData(self.model)
        self.rgb = mj.Renderer(self.model, HEIGHT, WIDTH)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.rgb.close()

    def camera(self):
        self.rgb.update_scene(self.d, camera="sensor")
        self.rgb.scene.flags[mj.mjtRndFlag.mjRND_SHADOW] = False
        return self.rgb.render()

    def run(self, case, observer=None):
        return self._cycle(case, observer, self.arm.home)

    def sequence(self, cases, observer=None):
        """Index new items between cycles without resetting the robot or world clock."""
        for index, case in enumerate(cases):
            if index and (
                norm2(self.d.site("tcp").xpos - STANDBY) > 0.008 or self.d.qpos[7:9].sum() < 0.07
            ):
                raise RuntimeError("Arm is not ready for the next item")
            yield self._cycle(case, observer, self.arm.home if index == 0 else None)

    def _cycle(self, case, observer, home):
        m, d = self.model, self.d
        actual = reset(m, d, case, home)
        start_time = d.time
        detector = Detector(self.camera())
        rng = np.random.default_rng([case.seed, 812])
        pending = deque()
        policy = Policy(case.method)
        monitor = Tracker()
        latest = None
        rows = []
        frames = []
        frame_i = 0
        prev_rate = d.qvel[:7].copy()
        parcel = m.body("parcel").id
        substeps = round(CONTROL / DT)
        # Render every nearest 500 Hz physics tick to 30 Hz. Use integer ticks
        # for 100 Hz control and enqueue measurements with their acquisition times.
        for tick in range(round((FINISH + 1) / DT)):
            t = round(tick * DT, 6)
            if case.speed_step and tick == round(case.speed_step[0] / DT):
                d.ctrl[8] = case.speed_step[1]
            capture = tick == round(frame_i / (FPS * DT)) and t <= CLOSE
            control = tick % substeps == 0
            if capture or control:
                mj.mj_forward(m, d)
            if capture:
                image = self.camera()
                measurement = detector.detect(image, t)
                noise = rng.normal(0, case.noise_mm * 0.001, 2)
                if case.blackout and case.blackout[0] <= t < case.blackout[1]:
                    measurement = None
                raw_error = error = None
                if measurement is not None:
                    raw_error = norm2(measurement.xy - d.xpos[parcel, :2])
                    measurement = replace(measurement, xy=measurement.xy + noise)
                    error = norm2(measurement.xy - d.xpos[parcel, :2])
                    pending.append((tick + round(case.delay_ms / (1000 * DT)), measurement))
                frames.append(
                    dict(
                        t=t,
                        detected=int(measurement is not None),
                        raw_error=raw_error,
                        measurement_error=error,
                        x=measurement.xy[0] if measurement else None,
                        y=measurement.xy[1] if measurement else None,
                        true_x=d.xpos[parcel, 0],
                        true_y=d.xpos[parcel, 1],
                    )
                )
                frame_i += 1
            if control:
                while pending and pending[0][0] <= tick:
                    _, latest = pending.popleft()
                    monitor.update(latest.t, latest.xy)
                    if t <= CLOSE:
                        policy.observe(latest)
                fb = self.arm.feedback(d)
                action = policy.act(t, fb)
                if action is None:
                    break
                dq = self.arm.command(d, action.pos, action.vel, action.close)
                xyz = d.xpos[parcel]
                extent = np.abs(d.xmat[parcel].reshape(3, 3)) @ np.full(3, HALF)
                rates = d.qvel[:7].copy()
                rate_diff = rates - prev_rate
                prev_rate = rates
                margin = np.minimum(
                    d.qpos[:7] - self.arm.limits[:, 0], self.arm.limits[:, 1] - d.qpos[:7]
                )
                pred = monitor.at(t) if latest else None
                row = dict(
                    t=t,
                    phase=action.phase,
                    x=xyz[0],
                    y=xyz[1],
                    z=xyz[2],
                    ex=extent[0],
                    ey=extent[1],
                    ez=extent[2],
                    block_speed=norm2(d.joint("block").qvel[:3]),
                    tx=fb.tcp[0],
                    ty=fb.tcp[1],
                    tz=fb.tcp[2],
                    gx=action.pos[0],
                    gy=action.pos[1],
                    gz=action.pos[2],
                    gap=fb.gap,
                    held=int(fb.grasp),
                    closing=int(action.close),
                    offset=norm2(fb.tcp[:2] - xyz[:2]),
                    tcp_error=norm2(fb.tcp - action.pos),
                    max_rate=float(np.max(abs(rates))),
                    max_accel=float(np.max(abs(rate_diff))) / CONTROL,
                    rate_change=float(np.sum(abs(rate_diff))),
                    margin=float(min(margin)),
                    home_error=norm2(fb.tcp - policy.initial),
                    image_t=latest.t if latest else None,
                    mx=latest.xy[0] if latest else None,
                    my=latest.xy[1] if latest else None,
                    px=pred[0] if latest else None,
                    py=pred[1] if latest else None,
                    stale_error=norm2(latest.xy - xyz[:2]) if latest else None,
                    kf_error=norm2(pred - xyz[:2]) if latest else None,
                )
                row.update({f"q{i + 1}": float(q) for i, q in enumerate(d.qpos[:7])})
                row.update({f"qd{i + 1}": float(v) for i, v in enumerate(rates)})
                row.update({f"ref{i + 1}": float(v) for i, v in enumerate(dq)})
                row.update(
                    dict(
                        jaw1=d.qpos[7],
                        jaw2=d.qpos[8],
                        travel=d.joint("travel").qpos[0],
                        qw=d.xquat[parcel, 0],
                        qx=d.xquat[parcel, 1],
                        qy=d.xquat[parcel, 2],
                        qz=d.xquat[parcel, 3],
                    )
                )
                rows.append(row)
                if observer:
                    observer(m, d, row, image)
            mj.mj_step(m, d)
            if abs(d.time - start_time - (tick + 1) * DT) > 1e-7 or not np.isfinite(d.time):
                raise RuntimeError("Physics clock reset")
        else:
            raise RuntimeError("Controller exceeded the task time bound")
        return summarize(case, actual, policy, rows, frames), rows, frames
