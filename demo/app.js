"use strict";
const methodNames = {
  snapshot: "单次定位",
  feedback: "视觉闭环",
  predict: "预测伺服",
  no_lead: "去掉时间预测",
  no_ff: "去掉速度前馈",
};
const phases = [
  "搜索目标",
  "估计运动",
  "接近目标",
  "下降对准",
  "夹爪闭合",
  "抬升验证",
  "搬运",
  "放入料框",
  "释放",
  "抬起夹爪",
  "返回起点",
  "撤回",
];
const outcomes = {
  sorted: "已分拣",
  miss: "抓空",
  slip: "滑落",
  misplaced: "错放",
  lost_target: "目标丢失",
  outside_workspace: "越界",
  insufficient_observations: "观测不足",
  unstable_lift: "抓取不稳",
};
const seconds = (t) => t.toFixed(2) + " s",
  mm = (n) => (n === null ? "—" : n.toFixed(2) + " mm");
let viewer;
try {
  viewer = threeView();
} catch (e) {
  viewer = flatView();
}
let trial,
  runset,
  values,
  playing = false,
  time = 0,
  prev = 0;
const ncol = LOGS.keys.length;
function decode(run) {
  const raw = unpack(run.samples, Float32Array),
    rows = [];
  for (let i = 0; i < raw.length; i += ncol) {
    const row = {};
    LOGS.keys.forEach((k, j) => (row[k] = raw[i + j]));
    rows.push(row);
  }
  return rows;
}
function sample(t) {
  const i = Math.min(values.length - 1, Math.floor(t * 20 + 0.0001)),
    a = values[i],
    b = values[i + 1];
  if (t >= trial.duration - 0.00001 || !b) return values.at(-1);
  const f = Math.min(1, Math.max(0, (t - a.t) / (b.t - a.t)));
  const row = {};
  const sign = a.qw * b.qw + a.qx * b.qx + a.qy * b.qy + a.qz * b.qz < 0 ? -1 : 1;
  for (const k of LOGS.keys) {
    if (["phase", "held", "mx", "my"].includes(k)) row[k] = a[k];
    else
      row[k] =
        f < 0.00001
          ? a[k]
          : a[k] + f * ((["qx", "qy", "qz", "qw"].includes(k) ? sign : 1) * b[k] - a[k]);
  }
  for (const [start, index] of trial.events) {
    if (start > t + 0.000001) break;
    row.phase = index;
  }
  return row;
}
function plot() {
  const [c, w, h] = ctx2d($("plot"));
  const X = (t) => 39 + ((w - 70) * t) / 2,
    Y = (p) => 12 + ((h - 40) * (0.14 - p)) / 0.4;
  c.font = "11px Segoe UI";
  c.textAlign = "right";
  c.fillStyle = "#61778a";
  for (const y of [-0.2, -0.1, 0, 0.1]) {
    c.fillText(Math.round(y * 1000), 32, Y(y) + 4);
    c.beginPath();
    c.moveTo(39, Y(y));
    c.lineTo(w - 30, Y(y));
    c.strokeStyle = "#e0e8ed";
    c.stroke();
  }
  c.textAlign = "center";
  for (const t of [0, 0.5, 1, 1.5, 2]) c.fillText(t.toFixed(1) + "s", X(t), h - 5);
  const lines = [
    ["my", "#c07827", [4, 3]],
    ["ty", "#315bb4", []],
    ["y", "#008374", []],
    ["py", "#a44494", [2, 3]],
  ];
  const end = Math.min(time, 2),
    now = sample(end);
  for (const [k, color, dash] of lines) {
    c.beginPath();
    c.strokeStyle = color;
    c.setLineDash(dash);
    c.lineWidth = dash.length ? 1.7 : 2;
    for (const row of values) {
      if (row.t > 2.001 || !Number.isFinite(row[k])) continue;
      c.lineTo(X(row.t), Y(row[k]));
    }
    c.stroke();
    if (Number.isFinite(now[k])) {
      c.beginPath();
      c.arc(X(end), Y(now[k]), 3.5, 0, Math.PI * 2);
      c.fillStyle = color;
      c.fill();
    }
  }
  c.setLineDash([4, 4]);
  c.beginPath();
  c.moveTo(X(end), 8);
  c.lineTo(X(end), h - 25);
  c.lineWidth = 1;
  c.strokeStyle = "#3e5d72";
  c.stroke();
  c.setLineDash([]);
}
function paint() {
  if (!trial) return;
  const r = sample(time);
  $("clock").textContent = time.toFixed(2) + " / " + seconds(trial.duration);
  $("seek").value = time;
  $("phase").textContent = phases[r.phase] + " · " + (trial.color === "red" ? "红" : "蓝") + "色";
  $("readout").textContent =
    "夹爪开度 " +
    ((r.jaw1 + r.jaw2) * 1000).toFixed(1) +
    " mm   |   方块高度 " +
    (r.z * 1000).toFixed(0) +
    " mm";
  viewer.draw(r, trial);
  plot();
}
function stop() {
  playing = false;
  $("play").textContent = time >= trial.duration ? "重播" : "播放";
}
function jump(t) {
  time = Math.min(t, trial.duration);
  stop();
  paint();
}
function chooseScene(seed, scene) {
  const match = LOGS.runs.find((g) => g.scene === scene && g.seed === seed);
  $("scene").value = match.scene;
  $("speed").replaceChildren(new Option("", match.v));
  $("delay").replaceChildren(new Option("", match.delay));
  $("seed").replaceChildren(new Option("", match.seed));
  selectSet();
}
function filter(items, key, field, fmt) {
  const select = $(field),
    options = Array.from(new Set(items.map((x) => x[key]))).sort((a, b) => a - b);
  const curr = Number(select.value);
  select.replaceChildren(...options.map((v) => new Option(fmt(v), v)));
  if (options.includes(curr)) select.value = curr;
  select.disabled = options.length <= 1;
  return items.filter((r) => r[key] === Number(select.value));
}
function selectSet() {
  let group = LOGS.runs.filter((g) => g.scene === $("scene").value);
  group = filter(
    group,
    "v",
    "speed",
    (v) => (Number(v.toFixed(2)) === v ? v.toFixed(2) : v) + " m/s",
  );
  group = filter(group, "delay", "delay", (v) => v + " ms");
  runset = filter(group, "seed", "seed", (n) => n + " · " + (n % 2 ? "蓝" : "红"));
  selectRun(runset.find((g) => g.method === (trial?.method || "predict")) || runset[0], false);
}
function selectRun(g, retain = true) {
  trial = g;
  values = decode(g);
  $("trial").textContent = g.suite + " / " + g.id.slice(3);
  $("seek").max = g.duration;
  $("choices").innerHTML = runset
    .map(
      (
        r,
      ) => `<tr class="${g === r ? "chosen" : ""}"><td><button>${methodNames[r.method]}</button></td>
    <td>${mm(r.error)}</td><td class="${r.result === "sorted" ? "ok" : "fail"}">${outcomes[r.result]}</td></tr>`,
    )
    .join("");
  [...$("choices").rows].forEach((row, i) => (row.onclick = () => selectRun(runset[i])));
  const success = g.result === "sorted",
    missed = g.result === "miss";
  let note =
    g.scene === "nominal"
      ? g.method === "snapshot"
        ? "锁定后不再更新目标，输送平台仍在运动。"
        : g.method === "feedback"
          ? "跟踪最新收到的观测值，保留了相机延迟。"
          : g.method === "predict"
            ? "通过卡尔曼估计补偿图像延迟，下降时逐步收短预测时间。"
            : g.method === "no_lead"
              ? "保留滤波和速度前馈，位置停留在观测时刻。"
              : "保留位置预测，关闭速度前馈。"
      : g.scene === "late_braking"
        ? "1.43 s 时输送平台急停。预测器还会短暂沿原速度外推。"
        : g.scene === "late_acceleration"
          ? "1.43 s 时输送速度从 0.03 增至 0.12 m/s。"
          : g.scene === "long_occlusion"
            ? "0.84–1.56 s 没有有效检测，控制器在闭合前撤回。"
            : g.scene === "short_occlusion"
              ? "0.84–1.06 s 没有有效检测，短时外推维持跟踪。"
              : g.scene === "rest"
                ? "检查相机标定、夹爪接触和静态搬运。"
                : "在检测后为两个坐标轴分别叠加独立高斯噪声。";
  if (g.scene === "local") {
    note = "本机记录，未计入主实验。附加定位噪声 " + g.noise + " mm。";
    if (g.blackout) note += " " + g.blackout.join("–") + " s 屏蔽检测。";
    if (g.step) note += " " + g.step[0] + " s 时目标台速改为 " + g.step[1] + " m/s。";
  }
  if (success) note += " 方块已稳定抬升并落入对应料框。";
  else if (missed) note += " 夹爪未形成有效夹持，随后执行撤回。";
  $("info").textContent = note;
  document
    .querySelectorAll("[data-time]")
    .forEach(
      (b) =>
        (b.disabled =
          { 0.5: "approach", 1.2: "descend", 1.75: "close", 2.65: "lift", 5.12: "release" }[
            b.dataset.time
          ] !== LOGS.phases[sample(+b.dataset.time).phase]),
    );
  jump(retain ? time : g.result === "lost_target" ? 1.45 : 1.75);
}

function presets(p) {
  if (p === "hard") {
    chooseScene(1220, "nominal");
    selectRun(runset[2]);
    jump(1.75);
  } else if (p === "lost") chooseScene(3000, "long_occlusion");
  else {
    const miss = LOGS.runs.find((r) => r.scene === "late_braking" && r.result === "miss");
    chooseScene(miss?.seed ?? 3000, "late_braking");
  }
}
function animate(now) {
  if (!playing) return;
  time = Math.min(trial.duration, time + ((now - prev) / 1000) * Number($("rate").value));
  prev = now;
  paint();
  if (time >= trial.duration) stop();
  else requestAnimationFrame(animate);
}
$("play").onclick = () => {
  if (playing) {
    stop();
    return;
  }
  if (time >= trial.duration) time = 0;
  playing = true;
  $("play").textContent = "暂停";
  prev = performance.now();
  requestAnimationFrame(animate);
};
$("home").onclick = () => jump(0);
$("seek").oninput = (e) => jump(Number(e.target.value));
$("plot").onclick = (e) =>
  jump(Math.min(2, Math.max(0, ((e.offsetX - 39) * 2) / ($("plot").clientWidth - 70))));
for (const id of ["scene", "speed", "delay", "seed"]) $(id).onchange = selectSet;
document.querySelectorAll("[data-time]").forEach((b) => (b.onclick = () => jump(+b.dataset.time)));
document.querySelectorAll("[data-view]").forEach(
  (b) =>
    (b.onclick = () => {
      document
        .querySelectorAll("[data-view]")
        .forEach((v) => v.classList.toggle("active", v === b));
      viewer.view(b.dataset.view);
      paint();
    }),
);
document
  .querySelectorAll("[data-preset]")
  .forEach((b) => (b.onclick = () => presets(b.dataset.preset)));
$("ranking").innerHTML = ["snapshot", "feedback", "predict"]
  .map((method) => {
    const group = LOGS.runs.filter((g) => g.suite === "main" && g.method === method);
    const n = group.filter((g) => g.result === "sorted").length;
    return `<div class="barrow"><span>${methodNames[method]}</span><div class="track"><b style="width:${(n / group.length) * 100}%"></b></div><strong>${n} / ${group.length}</strong></div>`;
  })
  .join("");
window.addEventListener("resize", () => paint());
const custom = LOGS.runs.find((r) => r.scene === "local");
if (custom) {
  $("scene").append(new Option("本机实验 · 自定义工况", "local"));
  chooseScene(custom.seed, "local");
} else {
  chooseScene(1220, "nominal");
  jump(2.55);
}
