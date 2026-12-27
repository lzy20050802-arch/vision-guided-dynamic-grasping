"""A short-horizon RGB-guided pick, verification, sort and recovery task."""

from dataclasses import dataclass

import numpy as np

from .motion import Feedback, blend, segment
from .settings import BINS, DECK, FLOOR, HALF, STANDBY
from .vision import Detection, Tracker

LOCK = 0.50
DESCEND = 1.20
CLOSE = 1.75
LIFT = 1.95
CARRY = 2.72
LOWER = 4.32
OPEN = 5.12
RETRACT = 5.40
RETURN = 6.10
FINISH = 7.35
GRAB_Z = DECK + HALF + 0.001
CLEAR = 0.268
RELEASE_Z = FLOOR + HALF + 0.010


@dataclass(frozen=True)
class Action:
    phase: str
    pos: np.ndarray
    vel: np.ndarray
    close: bool = False


def move(phase, t, t0, t1, a, b, close=False):
    pos, vel = segment(a, b, t - t0, t1 - t0)
    return Action(phase, pos, vel, close)


class Policy:
    """The policy only sees timestamped camera detections and proprioceptive feedback."""

    def __init__(self, method):
        self.method = method
        self.last = None
        self.filter = Tracker()
        self.frozen = None
        self.chosen = None
        self.failed = None
        self.lift_start = None
        self.drop_count = 0
        self.commit = None
        self.hold = np.array(STANDBY)
        self.initial = np.array(STANDBY)

    def observe(self, det: Detection):
        if self.frozen is not None and self.method == "snapshot":
            return
        if self.last is not None and det.color != self.last.color:
            return
        self.last = det
        self.filter.update(det.t, det.xy)

    def target(self, t):
        if self.method == "snapshot":
            return self.frozen.xy.copy(), np.zeros(2)
        if self.method == "feedback":
            return self.last.xy.copy(), np.zeros(2)
        # Aim ahead on approach, reduce the preview continuously to zero
        # by closure. Track the moving object while the fingers close.
        lead = min(0.10, max(0.0, (CLOSE - t) * 0.35))
        when = self.filter.t if self.method == "no_lead" else t + lead
        goal = self.filter.at(when)
        vel = self.filter.x[2:].copy()
        if self.method == "no_ff":
            vel[:] = 0
        elif 0 < CLOSE - t < 0.10 / 0.35 and self.method != "no_lead":
            vel *= 0.65
        return goal, vel

    def abort(self, t, fb, reason):
        self.failed = reason
        self.abort_t = t
        self.abort_xyz = fb.tcp.copy()
        return self.recovery(t)

    def recovery(self, t):
        overhead = self.abort_xyz.copy()
        overhead[2] = max(CLEAR, self.abort_xyz[2])
        if t < self.abort_t + 0.75:
            return move("recover", t, self.abort_t, self.abort_t + 0.75, self.abort_xyz, overhead)
        if t < self.abort_t + 2.25:
            return move(
                "return", t, self.abort_t + 0.75, self.abort_t + 2.25, overhead, self.initial
            )
        return None

    def act(self, t, fb: Feedback):
        if self.failed:
            return self.recovery(t)
        if t < LOCK:
            return Action("search" if self.last is None else "estimate", self.initial, np.zeros(3))
        if self.frozen is None:
            if self.filter.count < 5 or t - self.last.t > 0.35:
                return self.abort(t, fb, "insufficient_observations")
            self.frozen = self.last
            self.chosen = self.last.color
        if t < LIFT:
            if t < CLOSE and t - self.last.t > 0.46 and self.method != "snapshot":
                return self.abort(t, fb, "lost_target")
            goal, vel = self.target(t)
            if not (0.405 < goal[0] < 0.56 and -0.27 < goal[1] < 0.22):
                return self.abort(t, fb, "outside_workspace")
            if t < DESCEND:
                a = move("approach", t, LOCK, DESCEND, self.initial, np.r_[goal, 0.218])
                frac, _ = blend(t - LOCK, DESCEND - LOCK)
                return Action("approach", a.pos, a.vel + frac * np.r_[vel, 0.0])
            z, dz = segment(np.array(0.218), GRAB_Z, t - DESCEND, CLOSE - DESCEND)
            # Freeze the last valid *motion* estimate through the closing stroke.
            if t >= CLOSE:
                if self.commit is None:
                    self.commit = (goal, vel)
                goal, vel = self.commit
                goal = goal + (t - CLOSE) * vel
            return Action(
                "descend" if t < CLOSE else "close", np.r_[goal, z], np.r_[vel, dz], t >= CLOSE
            )

        if self.lift_start is None:
            if not fb.grasp:
                return self.abort(t, fb, "miss")
            self.lift_start = fb.tcp.copy()
            self.hold = np.r_[fb.tcp[:2], CLEAR]
        if t < OPEN:
            self.drop_count = 0 if fb.grasp else self.drop_count + 1
            if self.drop_count >= 7:
                return self.abort(t, fb, "slip")
        top = np.r_[BINS[self.chosen], CLEAR]
        bottom = np.r_[BINS[self.chosen], RELEASE_Z]
        if t < CARRY:
            return move("lift", t, LIFT, CARRY, self.lift_start, self.hold, True)
        if t < LOWER:
            return move("carry", t, CARRY, LOWER, self.hold, top, True)
        if t < OPEN:
            return move("lower", t, LOWER, OPEN, top, bottom, True)
        if t < RETRACT:
            return Action("release", bottom, np.zeros(3))
        if t < RETURN:
            return move("retract", t, RETRACT, RETURN, bottom, top)
        if t < FINISH:
            return move("return", t, RETURN, FINISH, top, self.initial)
        return None
