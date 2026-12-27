"""Build local browser assets from stored trajectories and the real workcell geometry."""

import argparse
import json
from pathlib import Path

import mujoco as mj
import numpy as np

from beltpick.cell import build_cell
from beltpick.evidence import columns, read_summary
from beltpick.replay import KEYS, PHASES, encode, trajectory
from beltpick.study import SUITES


def dump(file, name, payload):
    file.write_text(
        "const " + name + "=" + json.dumps(payload, separators=(",", ":"), allow_nan=False) + ";\n",
        encoding="ascii",
    )


def geometry():
    m = build_cell()
    parts = []
    meshes = {}
    for i in range(m.ngeom):
        geom = m.geom(i)
        if geom.group[0] == 3:
            continue
        shape = int(geom.type[0])
        if shape == mj.mjtGeom.mjGEOM_MESH:
            mi = int(geom.dataid[0])
            key = "m" + str(mi)
            if key not in meshes:
                fs = slice(m.mesh_faceadr[mi], m.mesh_faceadr[mi] + m.mesh_facenum[mi])
                v = m.mesh_vert[m.mesh_vertadr[mi] + m.mesh_face[fs].flatten()]
                n = m.mesh_normal[m.mesh_normaladr[mi] + m.mesh_facenormal[fs].flatten()]
                # Mesh-local vertices within ±0.32 m; 10 μm per integer.
                if np.max(abs(v)) >= 0.32767:
                    raise ValueError("Vertex outside packed range")
                meshes[key] = [
                    encode(np.rint(v * 1e5).astype("<i2")),
                    encode(np.rint(n * 127).astype("i1")),
                ]
        elif shape == mj.mjtGeom.mjGEOM_BOX:
            key = "box"
        elif shape == mj.mjtGeom.mjGEOM_CYLINDER:
            key = "cylinder"
        else:
            raise ValueError(f"Unknown geom {shape}")
        mat = geom.matid[0]
        rgb = m.mat_rgba[mat, :3] if mat >= 0 else geom.rgba[:3]
        parts.append(
            [
                int(geom.bodyid[0]),
                geom.name,
                key,
                geom.size.tolist(),
                geom.pos.tolist(),
                geom.quat.tolist(),
                rgb.tolist(),
            ]
        )
    bodies = [
        [m.body(i).name, int(m.body_parentid[i]), m.body_pos[i].tolist(), m.body_quat[i].tolist()]
        for i in range(m.nbody)
    ]
    return dict(meshes=meshes, parts=parts, bodies=bodies)


def trajectories(path):
    series = []
    for suite in SUITES:
        with np.load(path / (suite + ".npz"), allow_pickle=False) as data:
            for row in read_summary(path, suite):
                run = row["run"]
                c = columns(data, run)
                phase = data[run + "_phase"]
                series.append(trajectory(suite, row, c, phase))
    return dict(keys=KEYS + ["phase"], phases=PHASES, runs=series)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path("results"))
    parser.add_argument("--dest", type=Path, default=Path("demo/data"))
    args = parser.parse_args()
    args.dest.mkdir(parents=True, exist_ok=True)
    dump(args.dest / "cell.js", "CELL", geometry())
    dump(args.dest / "trials.js", "LOGS", trajectories(args.results))


if __name__ == "__main__":
    main()
