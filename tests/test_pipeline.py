"""Rendered integration and data-integrity tests, including expected failure cases."""

import csv
import json
from collections import Counter
from dataclasses import asdict, replace

import numpy as np
import pytest

from beltpick.benchmark import execute, write_csv
from beltpick.cell import reset
from beltpick.engine import Lab
from beltpick.evidence import verify
from beltpick.replay import PHASES, local_trials
from beltpick.settings import Case
from beltpick.study import design
from beltpick.vision import Detector


def test_design():
    main = Counter(case.seed for name, case in design("main"))
    other = Counter(case.seed for name, case in design("ablation"))
    assert main.keys() == other.keys()
    assert len(main) == 90
    assert set(main.values()) == {3}
    assert set(other.values()) == {2}
    assert len(list(design("stress"))) == 70
    assert len(list(design("static"))) == 10


@pytest.mark.render
def test_queue_recovers_without_resetting_arm(lab):
    cases = [Case(460, 0.1, 100, blackout=(0.84, 1.56)), Case(461, 0.06, 100)]
    cycles = lab.sequence(cases)
    first, _, _ = next(cycles)
    joints = lab.d.qpos[:7].copy()
    stamp = lab.d.time
    second, trace, _ = next(cycles)
    assert first["outcome"] == "lost_target"
    assert second["sorted"] and second["chosen"] == "blue"
    np.testing.assert_array_equal(joints, [trace[0][f"q{j + 1}"] for j in range(7)])
    assert lab.d.time > stamp + 7


@pytest.fixture(scope="module")
def lab():
    with Lab() as sim:
        yield sim


@pytest.mark.render
@pytest.mark.parametrize("seed", [410, 411])
def test_vision_and_physical_lift(lab, seed):
    case = Case(seed, 0.0, 100)
    label = reset(lab.model, lab.d, case, lab.arm.home)
    sensor = lab.camera()
    detector = Detector(sensor)
    hit = detector.detect(sensor, 0)
    assert hit.color == label
    assert np.linalg.norm(hit.xy - lab.d.body("parcel").xpos[:2]) < 0.005
    assert detector.detect(np.zeros_like(sensor), 0) is None
    with pytest.raises(ValueError):
        Detector(np.zeros_like(sensor))
    score, trace, _ = lab.run(case)
    assert score["sorted"] and score["grasp"] and score["elevated_s"] >= 0.5
    assert max(frame["z"] for frame in trace) > 0.2
    assert all(row["margin"] > 0 for row in trace)
    assert score["returns_home_m"] < 0.005


@pytest.mark.render
def test_time_and_contact(lab):
    r, trace, frames = lab.run(Case(1220, 0.10, 200))
    assert r["sorted"] == 1
    assert sum(f["detected"] for f in frames) > 35
    assert trace[0]["image_t"] is None
    for row in trace:
        if row["image_t"] is not None:
            assert row["image_t"] <= row["t"] - 0.2 + 1e-8
        if row["held"]:
            assert 0.032 <= row["gap"] <= 0.048
    assert r["close_error_m"] < 0.01
    assert [x["t"] for x in trace if x["phase"] == "close"][0] == 1.75


@pytest.mark.render
def test_loss_and_reset(lab):
    r, trace, _ = lab.run(Case(408, 0.1, 100, blackout=(0.84, 1.56)))
    assert r["outcome"] == "lost_target"
    assert all(not row["closing"] for row in trace)
    assert r["returns_home_m"] < 0.005
    r, _, _ = lab.run(Case(408, 0.1, 100))
    assert r["sorted"]


@pytest.mark.render
def test_rerun_and_corruption(lab, tmp_path):
    execute(lab, "smoke", tmp_path)
    verify(tmp_path, "smoke")
    path = tmp_path / "smoke.csv"
    with path.open() as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["sorted"] == "0"
    assert rows[-1]["sorted"] == "1"
    r, _, _ = lab.run(Case(402, 0.1, 200))
    assert r["close_error_m"] == pytest.approx(float(rows[-1]["close_error_m"]), abs=1e-7)
    rows[-1]["sorted"] = "0"
    with path.open("w", newline="") as f:
        field = csv.DictWriter(f, list(rows[0]))
        field.writeheader()
        field.writerows(rows)
    with pytest.raises(ValueError, match="outcome"):
        verify(tmp_path, "smoke")


def export_case(lab, case, folder):
    score, trace, _ = lab.run(case)
    folder.mkdir()
    write_csv(folder / "trace.csv", trace)
    (folder / "result.json").write_text(
        json.dumps({"case": asdict(case), "score": score}, allow_nan=False), encoding="utf-8"
    )
    return folder


@pytest.mark.render
def test_local_comparison(lab, tmp_path):
    case = Case(1220, 0.10, 200)
    a = export_case(lab, replace(case, method="feedback"), tmp_path / "feedback")
    b = export_case(lab, case, tmp_path / "predict")
    old, new = local_trials([a, b])
    assert old["result"] == "miss" and new["result"] == "sorted"
    assert new["scene"] == "local" and new["error"] < old["error"]
    assert [5.12, PHASES.index("release")] in new["events"]
    with pytest.raises(ValueError, match="Duplicate"):
        local_trials([b, b])
    changed = export_case(lab, replace(case, speed=0.09), tmp_path / "changed")
    with pytest.raises(ValueError, match="must match"):
        local_trials([a, changed])


@pytest.mark.render
def test_local_abort_and_damaged_trace(lab, tmp_path):
    folder = export_case(lab, Case(301, 0.10, 500), tmp_path / "abort")
    (item,) = local_trials([folder])
    assert item["result"] == "insufficient_observations" and item["error"] is None
    assert item["rms"] is None
    path = folder / "trace.csv"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text("".join(lines[:-1]), encoding="utf-8")
    with pytest.raises(ValueError, match="Duration mismatch"):
        local_trials([folder])
