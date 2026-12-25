# lceda-sim-agent · 嘉立创EDA 电路仿真验证 Agent

> 给嘉立创EDA 专业版工程（`.eprj3`）做“仿真验证 → 自动调参 → 回写复验 → 改版回归”的 AI Agent：
> 工程师只说要什么指标，Agent 负责跑通仿真、找出不达标器件、优化到标准值、写回工程并给出前后对比报告。

**参赛话题：`#嘉立创EDA AI生态热身赛`** ｜ 赛道：**AI Agent 赛道** ｜ 周期：2026-12-25 ~ 2027-02-12

> 当前状态：**W1 完成（2026-12-25）** —— 立项、仓库骨架、`lceda-pro` 桥接打通、3 个 `.eprj3` 案例工程已建立。
> 进度与周报见 [`docs/PROGRESS.md`](docs/PROGRESS.md)，目标验收表见 [`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md)，完整任务书见 [`docs/TASK.md`](docs/TASK.md)。

## 它解决什么问题

嘉立创EDA 专业版已开放 `lceda-pro` 命令行与 `.eprj3` 工程文件入口，AI 可以脚本化地建工程、画原理图、同步 PCB、自动布线、DRC、导出 Gerber/BOM/坐标。但 **CLI 没有 SPICE 仿真接口**（仿真需在 GUI 里装 NGspice 插件、手工设激励与测量），于是：

- 改一个反馈电阻 / 电容，指标（增益、带宽、`f0`、`Q`、失调、削顶）变没变，只能手工重跑；
- 换器件 / 改版后没有自动回归，指标退化靠人记得去查；
- 1% 容差下多少比例能达标、最敏感的是哪个器件，通常没有数据；
- 优化后的值写回 `.eprj3`、再确认 ERC/DRC 与仿真都没坏，仍是手工步骤。

`lceda-sim-agent` 把这几个断点接成一条可复现的闭环：

```
打开 .eprj3 → 导出网表/器件 → 补全并校验 SPICE 模型 → AC/TRAN 仿真 + 约束门禁
→ 不达标：自动扫参/优化（E96 标准值）→ 经 lceda-pro 回写器件值
→ ERC/DRC + 仿真复验 → 前后对比报告 + 可回滚快照
```

## 三个测试案例（`.eprj3` 真实工程）

| 案例 | 电路 | 验证目标 | 状态 |
|---|---|---|---|
| **C1** `c1_ne5532_amp` | NE5532 两级同相放大（每级 2×，总 4×），±12 V，47 Ω 输出隔离 + 10 kΩ 负载 | 增益 4.0 V/V ±5%、带宽 ≥200 kHz、失调 ≤50 mV、无削顶 | 原理图已建，ERC 1 条预期警告（单引脚 `IN` 网络） |
| **C2** `c2_bpf_20k` | NE5532 二阶 MFB 带通（R5=80k、R7=390、R6=160k、C1=C2=1 nF） | `f0` 20 kHz ±1%、`Q` 10 ±5%、增益 ≈1，输出 E96 标准值 | 原理图已建，ERC 1 条预期警告（`IN`） |
| **C3** `c3_sk_lpf_1k` | NE5532 Sallen-Key 二阶低通（R=15.8k、C=10 nF，单位增益） | `fc` 1 kHz ±5%、0 dB 通带；1% 容差蒙特卡洛达标率 ≥90% | 原理图已建，ERC 1 条预期警告（`IN`） |

每个案例目录（`cases/<id>/`）包含：

- `case.json`：器件清单（位号 / 立创编号 / 坐标 / 单元）、网络表（引脚 → 网络）、验证目标；
- `netlist.net`：由 `lceda-pro` 导出的 Protel 2.0 网表（真实运行产物）；
- `bom.csv`：由 `lceda-pro` 导出的 BOM；
- `build.json`：建工程全过程原始返回（放置、连线、NC、ERC 计数、耗时）；
- `project/`：工程镜像（`.eprj3` 及 `sch/`、`pcb/`、`panel/`），可直接用嘉立创EDA 专业版打开。

## 快速开始

**环境要求**（Windows 10/11）：

- 嘉立创EDA 专业版桌面客户端（内置 `lceda-pro` CLI，本机实测 **JLCEDA Pro 4.1.140**）；
- Python 3.10+（仅用标准库，无第三方依赖）；
- ngspice（W3 仿真阶段需要，后续补充安装说明）。

```bash
cd lceda-sim-agent
export PYTHONPATH=src            # PowerShell: $env:PYTHONPATH="src"

# 1) 检查 CLI 与桥接
python -m lceda_sim_agent doctor

# 2) 搜索立创商城器件（返回编号/封装/描述）
python -m lceda_sim_agent search "NE5532DR" "0603 10k"

# 3) 从 case.json 重建一个案例工程（headless，不弹窗）
python -m lceda_sim_agent build c1_ne5532_amp
python -m lceda_sim_agent build c2_bpf_20k
python -m lceda_sim_agent build c3_sk_lpf_1k

# 4) 打开已有案例工程做体检（ERC + 导出网表）
python -m lceda_sim_agent inspect c1_ne5532_amp

# 5) W1 冒烟测试（离线校验产物 + 在线 CLI 探测）
python tests/test_w1.py
```

说明：

- `lceda-pro` 不在默认位置时，用环境变量 `LCEDA_CLI` 指向 `lceda-pro.exe`；
- 新建工程默认落在嘉立创EDA 项目目录（`~/Documents/LCEDA-Pro/projects/<案例名>/`），`build` 结束会把工程目录镜像到 `cases/<id>/project/`；
- 同名工程已存在时，`build --rebuild <case>` 会打开工程、清空当前图页（网络标签/导线/器件）后按 `case.json` 重建；
- 所有编辑器操作都走 `lceda-pro invoke`（`open / invoke / session close --destroy`），**不直接读写磁盘上的 `.eprj3`**；会话结束即关闭，不残留进程。

## 目录结构

```
lceda-sim-agent/
├── README.md                 # 本文件
├── LICENSE                   # MIT
├── docs/
│   ├── TASK.md               # 参赛任务书（立项基线 v1.0）
│   ├── ACCEPTANCE.md         # 目标验收表 A1–A10
│   └── PROGRESS.md           # 周报与进度记录
├── src/lceda_sim_agent/
│   ├── lceda.py              # lceda-pro CLI 桥接（open/invoke/close/ERC/网表/BOM）
│   ├── cli.py                # 命令行：doctor / search / build / inspect
│   └── js/                   # 注入编辑器执行的 JS 片段
│       ├── create_project.js     # 新建 .eprj3 工程并打开原理图页
│       ├── activate_schematic.js # 打开已有工程时激活原理图页
│       ├── place_components.js   # 按立创编号放置器件（支持多单元，如 NE5532 两个 unit）
│       ├── wire_nets.js          # 引脚画短线 + 网络标签（同名相连）
│       ├── nc_pins.js            # 未用引脚打 NC
│       ├── clear_schematic.js    # 清空图页（重建用）
│       ├── check_erc.js          # 原理图 ERC
│       ├── export_netlist.js     # 导出 Protel2 网表
│       ├── export_bom.js         # 导出 BOM CSV
│       ├── probe_search.js       # 器件库搜索（含冷启动重试）
│       └── delete_project.js     # 删除工程（备用）
├── cases/                    # 三个案例：case.json + 网表 + BOM + 构建记录 + 工程镜像
├── tests/test_w1.py          # W1 冒烟测试
└── runs/                     # 运行产物（git 忽略）
```

## W1 验证结果（2026-12-25，真实运行）

| 项 | 结果 |
|---|---|
| `lceda-pro` 版本 | `JLCEDA Pro 4.1.140.8cc86230`（`E:/LCEDA-Pro/lceda-pro.exe`） |
| 桥接（headless） | `open → invoke → session close --destroy` 全通，单次建工程约 25–33 秒，退出无残留会话 |
| C1 建工程 | 放置 10 个图元（NE5532 双单元 + 5×10k + 47Ω + 2×100nF），24 根短线+网络标签，网表 9 个网络（`IN/A1/O1/A2/O2/OUT/VCC/VEE/GND`），ERC 1 条预期警告（`IN` 单引脚网络） |
| C2 建工程 | 放置 9 个图元（NE5532 双单元 + 80k/390/160k + 2×1nF + 2×100nF），19 根短线+标签，未用单元 3 个引脚打 NC，网表 7 个网络（`IN/A/INV/OUT/VCC/VEE/GND`），ERC 1 条预期警告 |
| C3 建工程 | 放置 8 个图元（NE5532 双单元 + 2×15.8k + 2×10nF + 2×100nF），17 根短线+标签，未用单元 3 个引脚打 NC，网表 7 个网络（`IN/N1/N2/OUT/VCC/VEE/GND`），ERC 1 条预期警告 |
| 工程镜像 | 3 个工程目录（各约 300 KB）已镜像到 `cases/<id>/project/`，可被嘉立创EDA 专业版直接打开 |

> 为什么 ERC 有 1 条 `SHOWDANDLING` 警告：`IN` 是外部输入网络，原理图上只有 1 个引脚（运放同相端 / 输入电阻），属于单引脚网络的正常提示；后续在仿真 spec 中由激励源驱动。

## 已知限制（W1 阶段）

- 目前只建了原理图（仿真对象），PCB 尚未同步；仿真、优化、回写复验在 W2–W5 实现；
- 案例里的 NE5532 用行为级模型（W2 起接入 ngspice），不等同于厂商 SPICE 模型；
- 器件来自立创商城库，具体料号见各案例 `bom.csv`（含 1% 电阻、C0G 电容）。

## 许可

MIT，见 [`LICENSE`](LICENSE)。第三方依赖（嘉立创EDA 专业版、ngspice）按其自身许可使用，不修改其源码。
