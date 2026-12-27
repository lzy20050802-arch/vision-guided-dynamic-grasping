"use strict";

const $ = (id) => document.getElementById(id);
function unpack(text, Type) {
  const raw = atob(text),
    bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return new Type(bytes.buffer);
}

function ctx2d(canvas) {
  const w = canvas.clientWidth,
    h = canvas.clientHeight,
    k = Math.min(2, window.devicePixelRatio);
  if (canvas.width !== Math.round(w * k) || canvas.height !== Math.round(h * k)) {
    canvas.width = Math.round(w * k);
    canvas.height = Math.round(h * k);
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(k, 0, 0, k, 0, 0);
  ctx.clearRect(0, 0, w, h);
  return [ctx, w, h];
}

// Use parent-to-link transforms and joint conventions exported from the compiled workcell.
function threeView() {
  const T = THREE,
    canvas = $("gl");
  const web = new T.WebGLRenderer({
    canvas,
    antialias: true,
    alpha: false,
    preserveDrawingBuffer: true,
  });
  web.setPixelRatio(Math.min(devicePixelRatio, 2));
  web.shadowMap.enabled = true;
  web.shadowMap.type = T.PCFSoftShadowMap;
  const scene = new T.Scene();
  scene.background = new T.Color(0x14283a);
  const camera = new T.PerspectiveCamera(36, 1, 0.012, 14);
  camera.up.set(0, 0, 1);
  const hemi = new T.HemisphereLight(0xe3efff, 0x91b0be, 1.82);
  hemi.position.set(0, 0, 1);
  scene.add(hemi);
  const light = new T.DirectionalLight(0xfff8ed, 2.22);
  light.position.set(0.6, -0.65, 1.9);
  light.castShadow = true;
  light.shadow.mapSize.set(1536, 1536);
  Object.assign(light.shadow.camera, {
    left: -1,
    right: 1,
    top: 1,
    bottom: -1,
    near: 0.25,
    far: 4,
  });
  light.shadow.normalBias = 0.001;
  light.shadow.bias = -0.00016;
  light.target.position.set(0.3, 0, 0.12);
  scene.add(light, light.target);
  const fill = new T.DirectionalLight(0xb4efe8, 0.84);
  fill.position.set(-0.35, 1.1, 0.8);
  scene.add(fill);
  const quat = ([w, x, y, z]) => new T.Quaternion(x, y, z, w).normalize();
  const groups = [],
    named = {},
    original = [];
  CELL.bodies.forEach(([name, parent, p, q], i) => {
    const node = new T.Group();
    node.position.fromArray(p);
    node.quaternion.copy(quat(q));
    (i ? groups[parent] : scene).add(node);
    named[name] = node;
    groups.push(node);
    original.push(node.quaternion.clone());
  });
  const meshCache = {};
  const box = new T.BoxGeometry(2, 2, 2);
  const cylinder = new T.CylinderGeometry(1, 1, 2, 48);
  cylinder.rotateX(Math.PI / 2);
  function geometry(key) {
    if (key === "box") return box;
    if (key === "cylinder") return cylinder;
    if (!meshCache[key]) {
      const [v, n] = CELL.meshes[key];
      const g = new T.BufferGeometry();
      const points = Float32Array.from(unpack(v, Int16Array), (x) => x * 1e-5);
      g.setAttribute("position", new T.BufferAttribute(points, 3));
      g.setAttribute("normal", new T.BufferAttribute(unpack(n, Int8Array), 3, true));
      meshCache[key] = g;
    }
    return meshCache[key];
  }
  const objects = {};
  CELL.parts.forEach(([body, id, key, scale, pos, q, rgb]) => {
    // The large ground proxy is replaced with a neutral infinite background.
    if (id === "backdrop") return;
    const color = new T.Color().setRGB(...rgb, T.SRGBColorSpace);
    const material = new T.MeshStandardMaterial({ color, roughness: 0.59, metalness: 0.11 });
    if (id === "bench") material.color.setHex(0x8fa7b6);
    if (id === "deck") material.color.setHex(0x203247);
    if (id.endsWith("_floor")) material.color.setHex(id.startsWith("red") ? 0xbd564b : 0x3567ad);
    const mesh = new T.Mesh(geometry(key), material);
    if (key === "box") mesh.scale.fromArray(scale);
    if (key === "cylinder") mesh.scale.set(scale[0], scale[0], scale[1]);
    mesh.position.fromArray(pos);
    mesh.quaternion.copy(quat(q));
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    groups[body].add(mesh);
    if (id) objects[id] = mesh;
  });
  const axis = new T.Vector3(0, 0, 1),
    local = new T.Quaternion();
  const aim = new T.Vector3(),
    eye = new T.Vector3();
  const tcp = new T.Object3D();
  tcp.position.set(0, 0, 0.103);
  named.hand.add(tcp);
  const ghost = new T.Mesh(
    new T.RingGeometry(0.029, 0.031, 48),
    new T.MeshBasicMaterial({
      color: 0xffc85b,
      side: T.DoubleSide,
      depthTest: false,
      transparent: true,
      opacity: 0.78,
    }),
  );
  ghost.renderOrder = 10;
  scene.add(ghost);
  let az = -0.84,
    el = 0.68,
    dist = 1.6,
    mode = "wide",
    drag = null,
    prevW = 0,
    prevH = 0;
  function view(id) {
    mode = id;
    [az, el, dist] =
      id === "wide" ? [-0.84, 0.66, 1.83] : id === "top" ? [0, 1.569, 1.95] : [0.28, 0.19, 0.52];
  }
  view("wide");
  canvas.onpointerdown = (e) => {
    drag = [e.clientX, e.clientY];
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove = (e) => {
    if (!drag) return;
    az -= (e.clientX - drag[0]) * 0.009;
    el = Math.min(1.569, Math.max(0.03, el + (e.clientY - drag[1]) * 0.009));
    drag = [e.clientX, e.clientY];
    paint();
  };
  canvas.onpointerup = canvas.onpointercancel = canvas.onlostpointercapture = () => (drag = null);
  canvas.onwheel = (e) => {
    e.preventDefault();
    dist = Math.min(3, Math.max(0.25, dist * Math.exp(e.deltaY * 0.001)));
    paint();
  };
  function draw(r, trial) {
    const w = canvas.clientWidth,
      h = canvas.clientHeight;
    if (prevW !== w || prevH !== h) {
      web.setSize(w, h, false);
      prevW = w;
      prevH = h;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    }
    for (let j = 1; j <= 7; j++) {
      const idx = j + 1;
      groups[idx].quaternion.copy(original[idx]).multiply(local.setFromAxisAngle(axis, r["q" + j]));
    }
    named.left_finger.position.y = r.jaw1;
    named.right_finger.position.y = -r.jaw2;
    named.platform.position.y = -0.17 + r.travel;
    named.parcel.position.set(r.x, r.y, r.z);
    named.parcel.quaternion.set(r.qx, r.qy, r.qz, r.qw).normalize();
    const red = trial.color === "red";
    objects.label.material.color.setHex(red ? 0xff2418 : 0x185aff);
    objects.sleeve.material.color.setHex(red ? 0xcc4540 : 0x336bbc);
    ghost.visible = r.t >= 0.5 && r.t < 1.76 && r.phase !== 11;
    ghost.position.set(r.gx, r.gy, 0.118);
    if (mode === "close") aim.set(r.tx, r.ty, r.tz + 0.027);
    else aim.set(0.265, 0, 0.25);
    const radius = dist * Math.max(1, 1.3 / camera.aspect);
    eye.set(Math.cos(az) * Math.cos(el), Math.sin(az) * Math.cos(el), Math.sin(el));
    camera.position.copy(aim).addScaledVector(eye, radius);
    camera.lookAt(aim);
    web.render(scene, camera);
  }
  return {
    view,
    draw,
    position: () => tcp.getWorldPosition(new T.Vector3()).toArray(),
    type: "webgl",
  };
}

function flatView() {
  $("gl").hidden = true;
  $("flat").hidden = false;
  $("watermark").textContent = "TOP VIEW · 2D";
  document.querySelectorAll("[data-view]").forEach((b) => (b.hidden = true));
  function draw(r, trial) {
    const [c, w, h] = ctx2d($("flat")),
      s = Math.min(w / 1.4, (h - 60) / 0.72);
    const x = (y) => w / 2 + y * s,
      y = (x) => h / 2 + (x - 0.29) * s;
    function rect(a, b, u, v, color) {
      c.fillStyle = color;
      c.fillRect(x(b) - (u * s) / 2, y(a) - (v * s) / 2, u * s, v * s);
    }
    rect(0.26, 0, 1.22, 0.82, "#38536a");
    rect(0.485, 0, 1.22, 0.2, "#192e41");
    rect(0.485, r.travel - 0.17, 0.728, 0.198, "#263f53");
    rect(0.222, -0.334, 0.16, 0.16, "#a54d47");
    rect(0.222, 0.334, 0.16, 0.16, "#335e9d");
    rect(r.x, r.y, 0.04, 0.04, trial.color === "red" ? "#ff603d" : "#509cff");
    c.strokeStyle = "#ffe089";
    c.beginPath();
    c.arc(x(r.gy), y(r.gx), 0.029 * s, 0, 2 * Math.PI);
    c.stroke();
    for (const z of [r.jaw1, -r.jaw2]) rect(r.tx, r.ty - z, 0.012, 0.034, "#eaf4ff");
    c.fillStyle = "#fff";
    c.fillText("2D 俯视图 · WebGL 不可用", 16, 78);
  }
  return { draw, view: () => {}, type: "2d" };
}
