"""Cartesian resolved-rate control for the seven arm joints, in SI units."""

from dataclasses import dataclass

import mujoco as mj
import numpy as np

from .settings import CONTROL, SEED_Q, STANDBY

DOWN = np.diag([1.0, -1.0, -1.0])
SPEED_CAP = np.array([1.9, 1.9, 1.9, 1.9, 2.2, 2.2, 2.2])


def blend(t, duration):
    """Rest-to-rest quintic, returning fraction travelled and its time derivative."""
    u = min(1.0, max(0.0, t / duration))
    return u**3 * (10 - 15 * u + 6 * u * u), 30 * u * u * (1 - u) ** 2 / duration


def segment(start, stop, elapsed, duration):
    frac, rate = blend(elapsed, duration)
    diff = np.subtract(stop, start)
    return start + frac * diff, rate * diff


def dls(jac, twist, damping=0.025):
    """Damped right inverse. J maps 7 joint rates to a world-frame 6D twist."""
    return jac.T @ np.linalg.solve(jac @ jac.T + damping**2 * np.eye(6), twist)


def rot_error(R):
    # Rotation vector from current tool frame to vertical, expressed in world axes.
    delta = np.empty(4)
    mj.mju_mat2Quat(delta, (DOWN @ R.reshape(3, 3).T).ravel())
    result = np.empty(3)
    mj.mju_quat2Vel(result, delta, 1.0)
    return result


@dataclass(frozen=True)
class Feedback:
    tcp: np.ndarray
    gap: float
    grasp: bool


class Arm:
    def __init__(self, model):
        self.model = model
        self.site = model.site("tcp").id
        self.J = np.empty((6, model.nv))
        self.limits = model.jnt_range[:7].copy()
        self.kp = model.actuator_gainprm[:7, 0].copy()
        self.kd = -model.actuator_biasprm[:7, 2].copy()
        self.parcel = model.geom("carton").id
        self.fingers = {model.body(n + "_finger").id for n in ("left", "right")}
        self.home = self.solve(STANDBY)

    def jacobian(self, d):
        mj.mj_jacSite(self.model, d, self.J[:3], self.J[3:], self.site)
        return self.J[:, :7]

    def solve(self, position, seed=SEED_Q):
        """Static IK for reset/diagnostics. No kinematic teleport during a trial."""
        d = mj.MjData(self.model)
        d.qpos[:7] = seed
        for _ in range(120):
            mj.mj_forward(self.model, d)
            e = np.r_[position - d.site_xpos[self.site], rot_error(d.site_xmat[self.site])]
            if np.linalg.norm(e) < 1e-6:
                return d.qpos[:7].copy()
            step = dls(self.jacobian(d), e)
            d.qpos[:7] = np.clip(
                d.qpos[:7] + np.clip(step, -0.13, 0.13),
                self.limits[:, 0] + 0.01,
                self.limits[:, 1] - 0.01,
            )
        raise ValueError(f"IK failed at {position}")

    def feedback(self, d):
        hits = set()
        for contact in d.contact:
            a, b = contact.geom
            if self.parcel in (a, b):
                hits.add(self.model.geom_bodyid[b if a == self.parcel else a])
        gap = float(d.qpos[7] + d.qpos[8])
        held = self.fingers.issubset(hits) and 0.032 < gap < 0.048
        return Feedback(d.site_xpos[self.site].copy(), gap, held)

    def command(self, d, position, velocity, close):
        e = position - d.site_xpos[self.site]
        v = velocity + np.array([14.0, 14.0, 18.0]) * e
        v /= max(1.0, float(np.linalg.norm(v)) / 0.75)
        twist = np.concatenate((v, 18.0 * rot_error(d.site_xmat[self.site])))
        dq = dls(self.jacobian(d), twist)
        dq /= max(1.0, float(np.max(np.abs(dq) / SPEED_CAP)))
        q = d.qpos[:7]
        dq = np.clip(
            dq, (self.limits[:, 0] + 0.012 - q) / CONTROL, (self.limits[:, 1] - 0.012 - q) / CONTROL
        )
        # Map desired velocity to the Panda's position servos. Compensate the
        # model's bias and damping, and lead by half a zero-order hold interval.
        ref = q + (0.5 * CONTROL + self.kd / self.kp) * dq + d.qfrc_bias[:7] / self.kp
        d.ctrl[:7] = np.clip(ref, self.limits[:, 0], self.limits[:, 1])
        d.ctrl[7] = 0 if close else 255
        return dq
