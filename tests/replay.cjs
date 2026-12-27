const { chromium } = require("playwright");
(async () => {
  const b = await chromium.launch({
    executablePath: process.env.BELTPICK_CHROMIUM,
    args: ["--enable-unsafe-swiftshader"],
  });
  try {
    const p = await b.newPage({ viewport: { width: 1360, height: 910 } });
    const errs = [];
    p.on("pageerror", (e) => errs.push(e.message));
    await p.goto(
      process.argv[2] ??
        require("url").pathToFileURL(require("path").resolve("demo/index.html")).href,
    );
    await p.waitForFunction(() => typeof trial !== "undefined" && trial);
    const out = await p.evaluate(() => {
      const local = LOGS.runs.filter((g) => g.scene === "local").length;
      if (local ? trial.scene !== "local" || runset.length !== local : trial.seed !== 1220) {
        throw Error("wrong initial selection");
      }
      let events = 0;
      const groups = Array.from(document.querySelectorAll("#scene option")).map((x) => x.value);
      const seen = new Set();
      const test = viewer,
        olddraw = test.draw;
      test.draw = () => {};
      const oldpaint = paint;
      paint = () => {};
      for (const item of LOGS.runs) {
        if (!groups.includes(item.scene)) throw Error("missing option");
        chooseScene(item.seed, item.scene);
        if (!runset.includes(item)) throw Error("missing trial " + item.id);
        selectRun(item);
        if (!document.querySelector("tr.chosen")) throw Error("selection failed");
        for (const [at, phase] of item.events) {
          if (sample(at).phase !== phase) throw Error("incorrect phase at " + at + "s");
          events++;
        }
        for (const button of document.querySelectorAll("[data-time]")) {
          if (item.result === "sorted" && button.disabled) throw Error("chapter disabled");
        }
        seen.add(item.id + item.suite);
      }
      const g = CELL.bodies,
        vs = new THREE.Vector3(0, 0, 0.103);
      let total = 0,
        err = 0;
      const objs = g.map(([n, p, v, q], i) => {
        const o = new THREE.Object3D();
        o.position.fromArray(v);
        return o;
      });
      for (let i = 1; i < 10; i++) objs[g[i][1]].add(objs[i]);
      let max = 0;
      for (const run of LOGS.runs) {
        const data = decode(run);
        for (const r of data) {
          for (let j = 1; j <= 7; j++) {
            const [w, x, y, z] = g[j + 1][3];
            const body = objs[j + 1];
            body.quaternion.set(x, y, z, w);
            body.rotateZ(r["q" + j]);
          }
          const pt = objs[9].localToWorld(vs.clone());
          max = Math.max(max, pt.distanceTo(new THREE.Vector3(r.tx, r.ty, r.tz)));
          if (Math.abs(Math.hypot(r.tx - r.x, r.ty - r.y) - r.offset) > 1e-6) err++;
          total++;
        }
      }
      paint = oldpaint;
      test.draw = olddraw;
      return { seen: seen.size, local, events, total, err, max, type: test.type };
    });
    console.log(out, errs);
    if (out.seen !== 530 + out.local || out.err || out.max > 1e-6 || errs.length)
      throw Error("viewer rejected");
  } finally {
    await b.close();
  }
})().catch((e) => {
  console.error(e.message);
  process.exitCode = 1;
});
