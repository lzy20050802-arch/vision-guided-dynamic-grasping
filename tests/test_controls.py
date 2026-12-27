import mujoco as mj
import numpy as np
import pytest

from beltpick.cell import build_cell, reset
from beltpick.motion import Arm, Feedback, blend, dls, rot_error
from beltpick.policy import Policy
from beltpick.settings import STANDBY, Case
from beltpick.vision import Detection, Tracker


@pytest.fixture(scope="module")
def system():
    m = build_cell()
    return m, Arm(m)


def test_blend():
    assert blend(-1, 0.4) == (0, 0)
    assert blend(0.5, 0.4) == (1, 0)
    assert blend(0.2, 0.4) == pytest.approx((0.5, 1.875 / 0.4))
    assert min(np.diff([blend(t, 2.0)[0] for t in np.linspace(0, 2, 500)])) > 0


@pytest.mark.parametrize(
    "p",
    [
        STANDBY,
        (0.49, -0.135, 0.096),
        (0.50, 0.08, 0.10),
        (0.222, 0.334, 0.053),
        (0.222, -0.334, 0.053),
    ],
)
def test_ik_position_and_rotation(system, p):
    m, a = system
    d = mj.MjData(m)
    d.qpos[:7] = a.solve(p)
    mj.mj_forward(m, d)
    np.testing.assert_allclose(d.site("tcp").xpos, p, atol=1e-6)
    assert np.linalg.norm(rot_error(d.site("tcp").xmat)) < 1e-6


def test_jacobian_central_difference(system):
    m, a = system
    d = mj.MjData(m)
    reset(m, d, Case(), a.home)
    analytic = a.jacobian(d).copy()
    h = 1e-6
    for j in range(7):

        def sample(delta, j=j):
            d.qpos[:7] = a.home
            d.qpos[j] += delta
            mj.mj_forward(m, d)
            return d.site("tcp").xpos.copy()

        np.testing.assert_allclose((sample(h) - sample(-h)) / (2 * h), analytic[:3, j], atol=1e-7)


def test_damped_inverse(system):
    m, a = system
    d = mj.MjData(m)
    d.qpos[:7] = [0, -0.25, 0, -0.465, 0, 1.5, 0]
    mj.mj_forward(m, d)
    J = a.jacobian(d)
    v = np.array([0.0, 0.0, 0.05, 0.0, 0.0, 0.0])
    direct = np.linalg.pinv(J) @ v
    damped = dls(J, v)
    assert np.linalg.norm(damped) < np.linalg.norm(direct) * 0.1
    assert np.linalg.norm(J @ damped - v) > np.linalg.norm(J @ direct - v)


def test_filter_timestamps():
    kf = Tracker()
    with pytest.raises(ValueError):
        kf.at(0)
    for i in range(30):
        kf.update(i / 30, np.array([0.48, 0.08 * i / 30]))
    np.testing.assert_allclose(kf.at(1.2), [0.48, 0.096], atol=1e-4)
    np.testing.assert_allclose(kf.P, kf.P.T, atol=1e-12)
    assert np.min(np.linalg.eigvalsh(kf.P)) >= 0
    with pytest.raises(ValueError):
        kf.update(0.2, np.zeros(2))


def test_missing_measurements_trigger_recovery():
    p = Policy("predict")
    state = Feedback(np.array(STANDBY), 0.08, False)
    assert p.act(0.0, state).phase == "search"
    assert p.act(0.5, state).phase == "recover"
    assert p.failed == "insufficient_observations"
    assert p.act(3.0, state) is None


def test_snapshot_is_frozen_while_feedback_updates():
    for name in ("snapshot", "feedback"):
        p = Policy(name)
        for i in range(6):
            p.observe(Detection(0.25 + i * 0.04, np.array([0.485, -0.12]), "blue", (0, 0)))
        p.act(0.5, Feedback(np.array(STANDBY), 0.08, False))
        p.observe(Detection(0.55, np.array([0.485, -0.09]), "blue", (0, 0)))
        assert p.target(0.56)[0][1] == pytest.approx(-0.12 if name == "snapshot" else -0.09)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"delay_ms": -1},
        {"noise_mm": 99},
        {"speed": 0.3},
        {"method": "typo"},
        {"blackout": (1.0, 0.0)},
    ],
)
def test_settings_reject_invalid_cases(kwargs):
    with pytest.raises(ValueError):
        Case(**kwargs)
