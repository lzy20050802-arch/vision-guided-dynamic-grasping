# Third-party notices

## Franka Emika Panda

Source: [Google DeepMind MuJoCo Menagerie, franka_emika_panda](https://github.com/google-deepmind/mujoco_menagerie/tree/0b8773ab17a2472e819ac366cd9f73d4df352435/franka_emika_panda).

The XML, referenced meshes, license, upstream documentation and preview in
[src/beltpick/assets/panda](src/beltpick/assets/panda) are redistributed under the
[Apache License 2.0](src/beltpick/assets/panda/LICENSE). The upstream description
credits Franka Emika's robot description. The original files are preserved.
BeltPick modifies the compiled model **at runtime**. It removes the single-robot
keyframe, adjusts arm damping and gripper gains, substitutes rectangular finger
pads, adds a TCP site, changes solver settings and adds a sorting cell. The offline
viewer contains a **converted and quantized** copy of the visible mesh geometry
and link transforms. These changes are part of BeltPick and are not upstream modifications.

## Three.js

[Three.js 0.160.0](https://github.com/mrdoob/three.js/tree/r160) is distributed
in [demo/vendor](demo/vendor). Copyright © 2010–2023 three.js authors.
See the [MIT license](demo/vendor/three.LICENSE.txt). The viewer runs locally
without a CDN connection.

## Project scope

These licenses apply to their respective components. The repository does not
bundle Python dependencies. No additional license has been granted for the
original project code. No endorsement by the model authors is implied.
