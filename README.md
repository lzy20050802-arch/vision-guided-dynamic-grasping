# BeltPick · 七轴机械臂视觉伺服与动态分拣

[English](README.en.md) · [控制与感知](docs/control.md) · [实验与失败分析](docs/experiments.md) · [安装和复现](docs/reproduce.md) · [结果汇总](media/summary.csv)

**相机晚了 200 ms，机械臂应该追哪一个位置？** 速度为 0.10 m/s 时，物体在这段时间内已移动 20 mm，相当于本项目方块边长的一半。BeltPick 在 MuJoCo 中用一台 Franka Panda 做单件动态分拣，比较单次定位、持续视觉反馈与带运动预测的位置视觉伺服。

![高速工况下的实际仿真回放，包括机械臂全景、夹爪和相机图像](media/pick.gif)

[高清 MP4](media/pick.mp4) · **离线交互**　下载并解压仓库，双击 [demo/index.html](demo/index.html)。可选全部 530 条记录，切换夹爪视角、俯视、慢放和关键时刻。GitHub 文件页面显示的是源码。也可以用 `python scripts/bundle.py` 导出单个 HTML 文件。

## 结果速览

主实验使用 3 档速度、3 档相机延迟、每个条件 10 个随机起点。三个控制器在相同的 90 组场景上测试。下面的误差是下达夹爪闭合指令时，夹爪中心与方块中心的水平距离，包含抓空样本。

| 方法 | 正确分拣 | 平均对准误差 | 末端跟踪 RMSE 均值 |
|---|---:|---:|---:|
| 单次视觉定位 | 0 / 90 | 84.60 mm | 3.81 mm |
| 持续视觉反馈 | 82 / 90 | 13.71 mm | 4.61 mm |
| 卡尔曼预测 + 速度前馈 | **90 / 90** | **1.57 mm** | **1.70 mm** |

预测伺服相对持续反馈，将平均对准误差降低 **88.6%**，多完成 8 次分拣。全部 8 次差异都出现在 **0.10 m/s、200 ms** 的组合中，其余 8 个工况两者都通过。每格仅有 10 次，本结果不能推断实机成功率。

![主实验与消融对照，右上图突出比较四种持续跟踪方法](media/strategy.png)

- **单次定位为何全失？** 0.50 s 锁定一次，1.75 s 开始夹紧。即使在最慢、零延迟时，目标也移动了约 37.5 mm。这条基线用于展示旧目标和真实目标的区别，不代表工业拦截算法的性能。
- **预测和前馈各贡献了什么？** 在相同 90 组场景上，关闭时间外推后正确分拣 81 次。保留时间外推、关闭速度前馈仍有 90 次成功，但平均对准误差增至 3.21 mm。见 [180 次消融记录](results/ablation.csv)。
- **什么时候会失效？** 急停测试中 1 次抓空。相机长时失去目标时，控制器主动撤回 10 次，全部计为未完成。见 [70 次压力测试](results/stress.csv)。另有 [10 次静态抓取](results/static.csv)。

## 快速运行

使用 64 位 Python 3.11+、支持 OpenGL 的桌面环境。模型和网页资源随仓库提供，无需下载额外模型或训练权重。在仓库根目录执行以下命令。

```bash
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# Linux / macOS 使用 source .venv/bin/activate
python -m pip install -e ".[dev,reports]"
python -m beltpick.cli --method predict --speed 0.10 --delay-ms 200 --seed 1220
python -m beltpick.queue
python -m pytest -q
```

默认单次运行输出 `runs/trial/result.json`、`trace.csv` 和 `camera.csv`。仿真采用离屏渲染，不会弹出窗口。Linux 无桌面环境可以在仿真命令前加 `xvfb-run -a`，详见[复现指南](docs/reproduce.md)。

**查看刚刚跑出的动作**　执行 `python scripts/bundle.py runs/my-pick.html --trial runs/trial`，再用浏览器打开 `runs/my-pick.html`。可一次传入多个同工况、不同策略的目录，直接比较自己的实验。自定义结果单独显示，保留原来 530 次实验的统计。

```bash
# 用已有数据验证全部 530 次运行，只需要 NumPy 和本包源码
python -m beltpick.evidence results

# 运行三次小样例，或将 smoke 换成 all 从零重跑全部 530 次
python -m beltpick.benchmark --suite smoke --out runs/check
python -m beltpick.evidence runs/check --suite smoke
```

## 系统如何工作

```text
固定相机 RGB → 四点标定与 HSV 轮廓 → 带采集时间戳的延迟队列
                                             ↓
关节反馈 → 末端位姿 → 视觉伺服 ← 卡尔曼位置与速度估计
                        ↓              ↑
                    阻尼伪逆        任务状态机 ← 双指接触、开度
                        ↓
               关节伺服与夹爪 → 物理接触、抬升、搬运、释放
                                     ↓
                          仿真真值 → 独立评分与复核
```

| 模块 | 实现 |
|---|---|
| [物理场景](src/beltpick/cell.py) | 7 自由度机械臂、平行夹爪、单轴移动平台、40 mm 自由方块、双色料框 |
| [RGB 感知](src/beltpick/vision.py) | 平面单应性、轮廓筛选、匀速卡尔曼滤波 |
| [运动控制](src/beltpick/motion.py) | 五次插值、姿态误差、阻尼最小二乘、关节约束和动力学偏置补偿 |
| [任务策略](src/beltpick/policy.py) | 预抓取、下降、闭合、夹持判断、抬升、投放与失败撤回 |
| [仿真与计分](src/beltpick/engine.py) | 500 Hz 物理、100 Hz 控制、约 30 Hz 相机，均按仿真时间计 |
| [验证工具](src/beltpick/evidence.py) | 从缓存轨迹复核时间因果、接触状态、几何误差、末段稳定和对照配对 |

控制器读取图像检测、关节状态和夹爪接触。物体真实坐标与平台速度命令不进入运动决策。抓取全程使用实体接触，未通过位置覆盖或焊接约束固定方块。

## 使用边界

- 固定相机、已知顶面高度、规则带色标方块，一次处理一个目标。有限行程移动台近似直线输送带。连续示例在两件货之间重新上料和复位平台，保留机械臂状态和世界时钟。
- 该工程使用经典视觉、状态估计和模型控制，未训练神经网络。没有实物设备验证。夹爪运动相位按时间表触发，目标位置、抓取判定及撤回由反馈决定。
- 相机延迟和附加噪声为可控实验变量。1 mm 噪声施加在检测后的平面坐标，未模拟完整真实相机噪声分布。

模型来源为 [MuJoCo Menagerie 的 Panda](https://github.com/google-deepmind/mujoco_menagerie/tree/0b8773ab17a2472e819ac366cd9f73d4df352435/franka_emika_panda)，三维回放采用 Three.js。原始模型、浏览器依赖的许可证与改动说明见 [THIRD_PARTY.md](THIRD_PARTY.md)。
