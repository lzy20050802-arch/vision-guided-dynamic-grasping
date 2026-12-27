"""Build the workcell from an unmodified Menagerie Panda model and local geometry."""

from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco as mj
import numpy as np

from .settings import BIN_HALF, BINS, DECK, DT, FLOOR, HALF, LANE, MARKS, TAG_Z

PANDA = Path(__file__).parent / "assets" / "panda"
RED = (1.0, 0.085, 0.055)
BLUE = (0.025, 0.30, 1.0)


def vec(*values):
    return " ".join(f"{x:.8g}" for x in values)


def solid(parent, name, pos, size, color, *, collide=False, kind="box", **attrs):
    kwargs = dict(name=name, type=kind, pos=vec(*pos), size=vec(*size), rgba=vec(*color, 1))
    if not collide:
        kwargs.update(contype="0", conaffinity="0", mass="0", group="1")
    return ET.SubElement(parent, "geom", **kwargs, **attrs)


def camera(parent, name, pos, target, fovy):
    z = np.subtract(pos, target)
    z /= np.linalg.norm(z)
    x = np.cross([0, 0, 1], z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    ET.SubElement(parent, "camera", name=name, pos=vec(*pos), xyaxes=vec(*x, *y), fovy=str(fovy))


def build_cell():
    root = ET.parse(PANDA / "panda.xml").getroot()
    root.find("compiler").set("meshdir", str(PANDA / "assets"))
    root.find("option").attrib.update(
        timestep=str(DT), cone="elliptic", impratio="10", iterations="40", tolerance="1e-10"
    )
    root.remove(root.find("keyframe"))
    vis = ET.SubElement(root, "visual")
    ET.SubElement(vis, "global", offwidth="1280", offheight="800")
    ET.SubElement(vis, "quality", offsamples="0", shadowsize="2048")
    ET.SubElement(vis, "map", znear=".008", zfar="12")
    ET.SubElement(
        vis, "headlight", ambient=".35 .35 .37", diffuse=".43 .43 .43", specular=".12 .12 .12"
    )
    w = root.find("worldbody")
    hand = w.find(".//body[@name='hand']")
    ET.SubElement(hand, "site", name="tcp", pos="0 0 0.103", rgba="0 0 0 0", size=".001")
    for side in ("left", "right"):
        finger = hand.find(f"body[@name='{side}_finger']")
        for g in list(finger.findall("geom")):
            if g.get("class", "").startswith("fingertip_pad"):
                finger.remove(g)
        # Replace the five small pad boxes by a single compliant rectangular surface.
        solid(
            finger,
            side + "_pad",
            (0, 0.0039, 0.0445),
            (0.009, 0.0045, 0.010),
            (0.09, 0.12, 0.16),
            collide=True,
            friction="1.6 .008 .0003",
            condim="4",
            priority="2",
            solref=".005 1",
            solimp=".94 .995 .001",
        )
    # Command jaw aperture via the original split tendon and position servo.
    grip = root.find("actuator/general[@name='actuator8']")
    grip.set("gainprm", vec(1800 * 0.04 / 255, 0, 0))
    grip.set("biasprm", "0 -1800 -22")
    grip.set("forcerange", "-45 45")
    for a in list(root.find("actuator"))[:7]:
        kp = float(a.get("gainprm"))
        a.set("biasprm", vec(0, -kp, -kp * 0.038))

    ET.SubElement(
        w,
        "light",
        pos=".6 -.45 1.8",
        dir="-.25 .4 -1",
        diffuse=".52 .52 .50",
        specular=".1 .1 .1",
        directional="true",
        castshadow="true",
    )
    camera(w, "sensor", (1.005, -0.04, 0.775), (LANE, -0.04, TAG_Z), 36)
    camera(w, "overview", (1.29, 0.90, 0.97), (0.285, 0, 0.27), 43)
    camera(w, "wide", (1.30, -1.08, 1.14), (0.265, 0.00, 0.27), 38)
    camera(w, "tool", (0.97, 0.18, 0.39), (0.455, -0.055, 0.15), 33)

    graphite = (0.077, 0.109, 0.153)
    metal = (0.43, 0.52, 0.59)
    teal = (0.22, 0.63, 0.57)
    solid(w, "backdrop", (0, 0, -0.14), (10, 10, 0.02), (0.105, 0.133, 0.18))
    solid(w, "bench", (0.245, 0, -0.041), (0.50, 0.63, 0.041), (0.66, 0.71, 0.74), collide=True)
    solid(w, "plinth", (0, 0, -0.0005), (0.136, 0.004), graphite, kind="cylinder")
    for i in range(12):
        t = i * np.pi / 6
        solid(
            w,
            f"bolt{i}",
            (0.12 * np.cos(t), 0.12 * np.sin(t), 0.004),
            (0.005, 0.002),
            metal,
            kind="cylinder",
        )
    for i, x in enumerate((0.371, 0.599)):
        solid(w, f"rail{i}", (x, 0, 0.035), (0.011, 0.61, 0.036), graphite, collide=True)
        solid(w, f"stripe{i}", (x, 0, 0.071), (0.004, 0.60, 0.001), teal)
        for j in range(13):
            solid(w, f"tick{i}_{j}", (x, -0.54 + 0.09 * j, 0.072), (0.008, 0.002, 0.001), metal)
    solid(w, "belt_base", (LANE, 0, 0.038), (0.101, 0.61, 0.018), graphite)
    platform = ET.SubElement(w, "body", name="platform", pos=vec(LANE, -0.17, DECK - 0.008))
    ET.SubElement(platform, "joint", type="slide", axis="0 1 0", name="travel")
    solid(
        platform,
        "deck",
        (0, 0, 0),
        (0.10, 0.364, 0.008),
        (0.14, 0.19, 0.24),
        collide=True,
        mass="2.5",
        friction="1.1 .005 .0001",
        solref=".005 1",
    )
    for j in range(18):
        solid(
            platform,
            f"slat{j}",
            (0, -0.34 + j * 0.04, 0.0081),
            (0.098, 0.00065, 0.00010),
            (0.24, 0.30, 0.36),
        )
    ET.SubElement(
        root.find("actuator"),
        "velocity",
        name="belt",
        joint="travel",
        kv="350",
        ctrllimited="true",
        ctrlrange="0 .12",
        forcerange="-60 60",
    )
    for i, (x, y) in enumerate(MARKS):
        solid(w, "post" + str(i), (x, y, TAG_Z / 2), (0.012, TAG_Z / 2), graphite, kind="cylinder")
        solid(w, "mark" + str(i), (x, y, TAG_Z), (0.008, 0.0002), (0.9, 1.0, 0.03), kind="cylinder")
    for label, (x, y) in BINS.items():
        tint = (0.71, 0.32, 0.30) if label == "red" else (0.23, 0.47, 0.69)
        a = BIN_HALF
        solid(
            w,
            label + "_floor",
            (x, y, FLOOR / 2),
            (a + 0.008, a + 0.008, FLOOR / 2),
            tint,
            collide=True,
        )
        for sign in (-1, 1):
            solid(
                w,
                label + f"x{sign}",
                (x + sign * (a + 0.004), y, FLOOR + 0.018),
                (0.004, a + 0.008, 0.018),
                tint,
                collide=True,
            )
            solid(
                w,
                label + f"y{sign}",
                (x, y + sign * (a + 0.004), FLOOR + 0.018),
                (a, 0.004, 0.018),
                tint,
                collide=True,
            )
    cube = ET.SubElement(w, "body", name="parcel", pos=vec(LANE, -0.17, DECK + HALF))
    ET.SubElement(cube, "freejoint", name="block")
    solid(
        cube,
        "carton",
        (0, 0, 0),
        (HALF,) * 3,
        (0.81, 0.79, 0.75),
        collide=True,
        mass=".05",
        friction="1 .005 .0001",
        solref=".005 1",
        condim="4",
    )
    solid(cube, "label", (0, 0, HALF), (0.018, 0.018, 0.0001), RED)
    solid(cube, "sleeve", (0, 0, 0.002), (0.0201, 0.0201, 0.010), (0.78, 0.40, 0.39))
    return mj.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))


def reset(model, data, case, home):
    """Only the environment owns initial poses. The controller receives no seed or belt speed."""
    if home is not None:
        mj.mj_resetData(model, data)
        data.qpos[:7] = home
        data.qpos[7:9] = 0.04
        data.ctrl[:7] = home
        data.ctrl[7] = 255
    else:
        # Between finished cycles only: unload the old item and re-index the
        # finite carriage. Time, robot joint states and actuators are untouched.
        data.joint("travel").qpos[:] = 0
        data.joint("block").qpos[3:] = (1, 0, 0, 0)
        data.joint("block").qvel[:] = 0
        data.qacc_warmstart[9:] = 0
    rng = np.random.default_rng(case.seed)
    initial = (rng.uniform(0.446, 0.524), rng.uniform(-0.208, -0.132))
    is_red = case.seed % 2 == 0
    color = "red" if is_red else "blue"
    model.geom("label").rgba[:3] = RED if is_red else BLUE
    model.geom("sleeve").rgba[:3] = (0.78, 0.40, 0.39) if is_red else (0.29, 0.48, 0.77)
    data.joint("block").qpos[:3] = [*initial, DECK + HALF + 0.00005]
    data.joint("block").qvel[1] = case.speed
    data.joint("travel").qvel[0] = case.speed
    data.ctrl[8] = case.speed
    mj.mj_forward(model, data)
    return color
