# 安装、复现与导出

## 1. 可以不安装仿真环境

下载完整仓库并解压，打开 [demo/index.html](../demo/index.html)。模型、Three.js 和实验记录均为本地文件。首次加载需要解析约 17 MB 的网页数据。浏览器支持 WebGL 时可旋转和缩放，不支持时回退为二维俯视。回放页按 20 Hz 抽帧，表格指标来自原始 100 Hz 控制记录。

建议先查看默认的种子 1220。点击「夹爪闭合」，切换视觉闭环与预测伺服，再点「急停抓空」或「遮挡撤回」。图表显示前 2 s 的沿输送方向坐标，黄圈表示控制目标在抓取平面上的投影。真实夹持还取决于高度、两指接触与物体运动。

只需标准库即可从仓库打包独立网页。

```bash
python scripts/bundle.py dist/BeltPick.html
```

只复核数据时，`beltpick.evidence` 加上 NumPy 就足够。若没有安装 Python 包，可在仓库根目录使用以下命令。

```bash
python -c "import sys,runpy;sys.path.insert(0,'src');runpy.run_module('beltpick.evidence',run_name='__main__')" results
```

## 2. 安装

所有命令从含 `pyproject.toml` 的仓库根目录运行。Windows 本次使用 CPython 3.13.14，Ubuntu 24.04.5 使用 CPython 3.12.3。推荐使用 64 位 Python 3.12 或 3.13。需要 OpenGL 上下文，即使不显示相机窗口也要能渲染。

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,reports]"
.\.venv\Scripts\python.exe -m beltpick.cli
.\.venv\Scripts\python.exe -m pytest -q
```

如需固定到本项目测试时的直接依赖版本，安装时加 `-c requirements-tested.txt`。仅运行控制器可安装 `python -m pip install -e .`。后文的 `python` 应指向此虚拟环境，可以使用完整路径替代，无需更改 PowerShell 执行策略。

**Ubuntu 24.04 无图形桌面**

```bash
sudo apt update
sudo apt install python3-venv xvfb xauth libgl1-mesa-dri libglfw3
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev,reports]"
export OPENBLAS_NUM_THREADS=1 MUJOCO_GL=glfw LIBGL_ALWAYS_SOFTWARE=1
xvfb-run -a python -m beltpick.cli
xvfb-run -a python -m pytest -q
```

下文运行仿真或渲染的新命令在无桌面环境也需加 `xvfb-run -a`。复核离线记录、生成静态图表和打包 HTML 不需要实际相机渲染。相机依赖来自 MuJoCo，OpenCV 使用 headless 版本。

## 3. 单次仿真与任务队列

```bash
python -m beltpick.cli --seed 1220 --speed .10 --delay-ms 200 --method feedback --out runs/feedback
python -m beltpick.cli --seed 1220 --speed .10 --delay-ms 200 --method predict --out runs/predict
python -m beltpick.cli --seed 3003 --speed .10 --delay-ms 200 --speed-step 1.43 0 --out runs/brake
python -m beltpick.cli --seed 3000 --speed .10 --delay-ms 100 --blackout .84 1.56 --out runs/occluded
python -m beltpick.queue --out runs/queue
```

| 参数 | 说明 |
|---|---|
| `--method` | snapshot、feedback、predict、no_lead、no_ff |
| `--speed` | 平台初始速度，m/s。范围 0–0.12 |
| `--delay-ms` | 图像送达延迟，ms。300 ms 以上可能不足以在锁定前取得 5 次有效测量 |
| `--seed` | 非负整数。偶数为红，奇数为蓝。初始位置与扰动由此确定 |
| `--noise-mm` | 图像转平面后每个坐标轴的高斯噪声标准差，默认 1 mm |
| `--blackout` | 丢弃测量的开始与结束时间，单位 s，左闭右开 |
| `--speed-step` | 速度指令变动时刻与新设定速度，单位 s 和 m/s |
| `--out` | 输出目录。同名输出会覆盖，保留比较结果时请使用不同目录 |

每次运行输出 `camera.csv`、`trace.csv` 和 `result.json`。任务失败同样会生成测量和评分。先查看 `outcome` 和 `sorted`，再看 `close_error_m`。长时遮挡时预期未闭合，JSON 中该项为 null。仿真时钟按固定步长推进，命令耗时取决于渲染环境。

`beltpick.queue` 运行四件预设流程，演示长时遮挡后的恢复。每个物体拥有单独轨迹文件，`queue.csv` 记录持续累加的世界时间。

### 回放自己刚刚运行的策略

安装本项目后，完成上面两次种子 1220 的运行。用以下命令导出同工况对照页，也可单独回放其他案例。

```bash
python scripts/bundle.py runs/compare.html --trial runs/feedback runs/predict
python scripts/bundle.py runs/brake.html --trial runs/brake
```

打开生成的 HTML，默认进入「本机实验」。输入目录必须含同一次 `beltpick.cli` 生成的 `trace.csv` 和 `result.json`。比较组要求除控制策略外的全部参数一致，每种策略只能出现一次。程序检查时序、总时长与闭合误差，不会把本机结果合并进主实验统计。页面包含导出瞬间的数据，重跑后需重新导出。轨迹画面按 20 Hz 抽帧，阶段名称使用原始 100 Hz 控制记录中的切换时刻。

## 4. 批量实验

```bash
python -m beltpick.benchmark --suite smoke --out runs/check
python -m beltpick.evidence runs/check --suite smoke
python -m beltpick.benchmark --suite all --out runs/study
python -m beltpick.evidence runs/study
python scripts/analyze.py --results runs/study --out runs/figures
```

`smoke` 是相同初始条件下的三次小样例。`all` 依次完成 main、ablation、static、stress。可以单独运行和验证某一个子集。一次存档在整个子集完成后写出，意外中断时从受影响的子集重跑。重绘整套图表需要四个子集。不同数值库或渲染驱动可能引入差异，重点检查判定和误差分布。

查看本仓库已存档的 530 次数据：

```bash
python -m beltpick.evidence results
python scripts/analyze.py --results results --out runs/figures
```

复核程序对主实验和消融的配对关系、时间戳、夹持与稳定放置、实际限位、速度参考和汇总指标进行检查。种子与实验定义见 [study.py](../src/beltpick/study.py)，字段说明见 [实验文档](experiments.md)。

## 5. 视频、三维网页与测试

```bash
python scripts/render_demo.py --out runs/video
python scripts/export_viewer.py --results results --dest demo/data
python scripts/bundle.py dist/BeltPick.html
python -m ruff check src scripts tests
python -m ruff format --check src scripts tests
python -m build --wheel
```

`render_demo.py` 从头运行种子 1220，输出 GIF、MP4 和预览图。视频右下角在停止采图后保留最后一张画面。`export_viewer.py` 按仿真记录生成三维资源，会覆盖指定目录的 `cell.js` 和 `trials.js`。网页用已记录的关节位置做正运动学，还原每个连杆、手指与方块。它没有在浏览器里重新求解物理系统。独立网页包含模型及渲染库的许可信息。

可选的页面测试需要 Node.js、Playwright 和 Chromium。使用已有 Chromium 时可以通过 `BELTPICK_CHROMIUM` 指定可执行文件。

```bash
npm install --no-save --package-lock=false playwright
npx playwright install chromium
node tests/replay.cjs
```

## 6. 本次验证记录

- Windows 完成两轮完整实验后，又在全新环境从发布包独立复跑。四份汇总 CSV 和 1,598 个存档数组的内容一致。530 条是唯一的预设实验数，重复运行不重复计数。
- Windows 和 Ubuntu 各通过 25 项自动化测试。Ubuntu 使用 Xvfb 和软件渲染运行了 0.10 m/s、200 ms 的全部 30 个主实验样本，结论与 Windows 一致，并完成四件队列。
- 在 Ubuntu 安装由 Windows 构建的 Python wheel 后，离线复核全部记录，并从头运行三次小样例。
- 浏览器逐一检查了 530 个可选记录和 5,188 个阶段起点。70,876 个存档画面中的关节角正解与 TCP 记录最大偏差小于 0.001 mm。此数值仅为回放重建误差，不能用来描述机械臂抓取精度。

## 常见问题

- **GLFW 或 OpenGL 初始化失败**。检查当前图形驱动或 Linux 虚拟显示器。只有画面和仿真运行需要这一步。
- **缺少 mesh 文件**。确保复制了 `src/beltpick/assets/panda/assets` 内的 OBJ 和 STL。使用 wheel 时这些资源已经包含在内。
- **页面空白**。解压完整仓库，并保留 `demo/data` 和 `demo/vendor`。也可使用单文件版本。
- **没有生成报告**。检查是否安装了 `reports` 依赖，以及 `--results` 是否指向包含四个完整子集的目录。
