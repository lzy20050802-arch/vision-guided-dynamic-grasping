# BeltPick · Visual servoing for moving-object sorting

[中文](README.md) · [Trial-level CSV](results/main.csv) · [Summary table](media/summary.csv) · [Model and viewer notices](THIRD_PARTY.md)

How far should the gripper lead a delayed RGB measurement? At 0.10 m/s a 200 ms delay corresponds to half the width of a 40 mm block. This project runs a seven-axis Panda arm in MuJoCo and compares three visual policies under identical initial conditions.

![Physical pick and place with an external RGB camera and a close-up of the gripper](media/pick.gif)

[Video](media/pick.mp4) · For the offline 3D viewer, extract the whole repository and open `demo/index.html`. The Chinese interface includes all 530 episodes, draggable viewpoint, speed, delay, trial selector, gripper view and a scrubber. Run `python scripts/bundle.py` to export a self-contained HTML copy. The replay never needs a network connection.

## Paired test results

The main study crosses 3 speeds (0.03, 0.06, 0.10 m/s), 3 camera delays (0, 100, 200 ms) and 10 initial states. The same random block position and sequence of Gaussian coordinate perturbations are used across methods. The alignment metric is the true horizontal distance between gripper centre and block at the **start** of jaw closure. Misses count toward the mean.

| Method | Sorted | Mean alignment error | Mean per-run TCP tracking RMSE |
|---|---:|---:|---:|
| Snapshot at 0.50 s | 0/90 | 84.60 mm | 3.81 mm |
| Latest observation | 82/90 | 13.71 mm | 4.61 mm |
| Kalman projection + velocity feedforward | 90/90 | 1.57 mm | 1.70 mm |
| Without time projection | 81/90 | 9.77 mm | 2.04 mm |
| Without velocity feedforward | 90/90 | 3.21 mm | 3.71 mm |

All eight extra nominal successes were at 0.10 m/s and 200 ms delay. The snapshot control freezes a measurement 1.25 s before closing and serves as a stale-reference diagnostic. The two ablations share the main seeds but are counted separately. In ten additional late-stop tests one object was missed. During all ten long camera outages the arm retracted without closing. These aborted cycles count as failures.

![Comparison and condition-level outcomes](media/strategy.png)

## Quick start

Use 64-bit Python 3.11+ with a working OpenGL context. From the repository root, create and activate a virtual environment and run:

```bash
python -m pip install -e ".[dev,reports]"
python -m beltpick.cli --method predict --speed 0.10 --delay-ms 200 --seed 1220
python -m beltpick.queue
python -m pytest -q
python -m beltpick.evidence results
```

The CLI saves camera measurements, full-rate trajectories and scores under `runs/trial`. It renders offscreen. On a headless Linux machine use `xvfb-run -a` before simulation commands with `MUJOCO_GL=glfw` and `LIBGL_ALWAYS_SOFTWARE=1`. The evidence checker requires only NumPy plus the package source.

To replay that run, execute `python scripts/bundle.py runs/my-pick.html --trial runs/trial` and open `runs/my-pick.html` in a browser. To compare your own policies, pass multiple CLI output folders after `--trial`. All settings except the method must match. These runs stay separate from the published scores.

```bash
python -m beltpick.benchmark --suite all --out runs/study
python -m beltpick.evidence runs/study
python scripts/analyze.py --results runs/study --out runs/figures
python scripts/render_demo.py --out runs/video
python scripts/export_viewer.py --results runs/study --dest demo/data
```

To run three short representative episodes, use `--suite smoke` with both the benchmark and the evidence checker. For a late stop, use `python -m beltpick.cli --seed 3003 --speed .10 --delay-ms 200 --speed-step 1.43 0`. A GPU can accelerate rendering. The controller needs no training or learned weights.

## Design

- The camera detects a colored top label in RGB frames. Four fixed markers calibrate a homography at the known top-plane height. The policy receives delayed measurements and robot feedback. It has no access to block poses, ground-truth velocities or the platform command.
- A constant-velocity Kalman filter runs at image acquisition time. Queries extrapolate to control time plus a preview that tapers off before closure. The last estimated velocity drives the closing stroke.
- Control uses a 6 × 7 geometric Jacobian, a damped right inverse, a rest-to-rest quintic for each transfer segment and bounded joint rate references. MuJoCo executes compliant frictional contact throughout.
- Physics advances at 500 Hz, the controller at 100 Hz, and RGB capture at the nearest physics tick to 30 Hz. A sort requires a 50 mm lift sustained for 0.5 s with two-sided contact, followed by stable release entirely inside the correct bin.
- A finite sliding carriage approximates a conveyor. Each cycle has one upright cube. The four-item queue re-indexes the carriage and replaces the object **between** cycles while preserving arm state and world time. Long outages trigger recovery.
- This is a controlled simulation of planar picking with known heights and a fixed phase schedule. It does not validate real-time hardware, arbitrary objects or cluttered manipulation.

See [control design](docs/control.md), [experiment protocol](docs/experiments.md), [reproduction notes](docs/reproduce.md) and the [asset credits](THIRD_PARTY.md).
