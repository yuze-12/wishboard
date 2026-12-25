# lceda-sim-agent · 嘉立创EDA 电路仿真验证 Agent

> 给嘉立创EDA 专业版工程（`.eprj3`）做“仿真验证 → 自动调参 → 回写复验 → 改版回归”的 AI Agent：
> 工程师只说要什么指标，Agent 负责跑通仿真、找出不达标器件、优化到标准值、写回工程并给出前后对比报告。

**参赛话题：`#嘉立创EDA AI生态热身赛`** ｜ 赛道：**AI Agent 赛道** ｜ 周期：2026-12-25 ~ 2027-02-12

> 当前状态：**W3 完成（2026-12-25）** —— W1 立项/仓库/`lceda-pro` 桥接/3 个 `.eprj3` 案例工程；W2 网表解析 → 电路 IR → 模型映射 → ngspice 网表；W3 ngspice 批处理运行 + 指标函数 + 约束门禁（C1 五项约束全过）。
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
| **C3** `c3_sk_lpf_1k` | NE5532 Sallen-Key 二阶低通（R=15.8k、C=10 nF，单位增益） | 自然频率 `f0` 1 kHz ±5%（Q=0.5，-3 dB ≈ 648 Hz）；1% 容差蒙特卡洛达标率 ≥90% | 原理图已建，ERC 1 条预期警告（`IN`） |

每个案例目录（`cases/<id>/`）包含：

- `case.json`：器件清单（位号 / 立创编号 / 坐标 / 单元）、网络表（引脚 → 网络）、验证目标；
- `netlist.net`：由 `lceda-pro` 导出的 Protel 2.0 网表（真实运行产物）；
- `bom.csv`：由 `lceda-pro` 导出的 BOM；
- `build.json`：建工程全过程原始返回（放置、连线、NC、ERC 计数、耗时）；
- `circuit_ir.json`：网表解析后的电路 IR（器件、位号、参数值、引脚→网络）；
- `mapping.json`：器件 → SPICE 模型映射结果（含未映射告警与说明）；
- `sim_ac.cir` / `sim_tran.cir`：生成的 ngspice 网表（AC 扫频 / TRAN 瞬态）；
- `spec.json`：验证目标（测量项 + 约束表达式）；
- `metrics.json`：最近一次 `sim` 的结果（指标、约束判定、运行信息）；
- `project/`：工程镜像（`.eprj3` 及 `sch/`、`pcb/`、`panel/`），可直接用嘉立创EDA 专业版打开。

## 快速开始

**环境要求**（Windows 10/11）：

- 嘉立创EDA 专业版桌面客户端（内置 `lceda-pro` CLI，本机实测 **JLCEDA Pro 4.1.140**）；
- Python 3.10+（W1–W2 仅标准库；W3 起需要 `numpy`：`pip install numpy`）；
- ngspice（W3 仿真需要）：把路径写入环境变量 `NGSPICE`，或在本目录建 `config.local.json`：
  `{"ngspice": "C:/path/to/ngspice.exe"}`（该文件已 git 忽略）。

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

# 5) W2：网表 → 电路 IR → 模型映射 → ngspice 网表
python -m lceda_sim_agent ir c1_ne5532_amp          # cases/<id>/circuit_ir.json
python -m lceda_sim_agent map c1_ne5532_amp         # cases/<id>/mapping.json
python -m lceda_sim_agent spice c1_ne5532_amp --all # sim_ac.cir + sim_tran.cir

# 6) W3：跑 ngspice + 指标 + 约束门禁（写 cases/<id>/metrics.json 与 runs/sim/<id>_<ts>/）
python -m lceda_sim_agent sim c1_ne5532_amp
python -m lceda_sim_agent sim c2_bpf_20k
python -m lceda_sim_agent sim c3_sk_lpf_1k

# 7) 测试（W1 + W2 + W3）
python tests/test_w1.py
python tests/test_w2.py
python tests/test_w3.py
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
├── models/
│   ├── opamp.lib             # 行为级运放（NE5532/TL072/OP07：单极点+压摆+摆幅+失调）
│   └── discrete.lib          # 通用二极管/三极管模型
├── src/lceda_sim_agent/
│   ├── lceda.py              # lceda-pro CLI 桥接（open/invoke/close/ERC/网表/BOM）
│   ├── netlist.py            # Protel 2.0 网表解析 → 电路 IR；阻容值解析
│   ├── models.py             # 器件 → SPICE 模型映射（LCSC/MPN/封装），未映射显式告警
│   ├── spice.py              # 电路 IR → ngspice 网表（AC/TRAN，多单元运放处理，wrdata 控制块）
│   ├── runner.py             # ngspice 批处理运行（隐藏窗口）、wrdata CSV 解析
│   ├── measure.py            # 指标函数（增益/dB/带宽/f0/Q/失调/峰峰值/削顶…）
│   ├── cli.py                # 命令行：doctor / search / build / inspect / ir / map / spice / sim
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
├── cases/                    # 三个案例：case.json + 网表/BOM/IR/映射/SPICE + spec/metrics + 工程镜像
├── tests/test_w1.py          # W1 冒烟测试（案例产物、网络引脚、ERC、单元映射、CLI）
├── tests/test_w2.py          # W2 测试（网表解析、模型映射、ngspice 网表生成、未映射告警）
├── tests/test_w3.py          # W3 测试（指标函数合成用例、三案例真实仿真、约束判定）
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

## W2 验证结果（2026-12-25，真实运行）

| 项 | 结果 |
|---|---|
| 网表解析 | 3 个案例的 `netlist.net` 全部解析为 `circuit_ir.json`：C1 9 器件 / 9 网络、C2 8 器件 / 7 网络、C3 7 器件 / 7 网络；阻容值解析正确（10kΩ→10000、100nF→1e-7、15.8kΩ→15800、10nF→1e-8） |
| 模型映射 | 全部器件映射成功（`unmapped: []`）：C1 = NE5532 双运放×1 + R×6 + C×2；C2 = NE5532×1 + R×3 + C×4；C3 = NE5532×1 + R×2 + C×4；C2/C3 的未用单元 B 记为 `skipped` 并在网表注释中说明 |
| 未映射告警 | 构造未知器件 → `unmapped` 列表含该位号，`generate()` 抛 `SpiceError`，不会静默跳过（`tests/test_w2.py` 覆盖） |
| ngspice 网表 | 生成 `sim_ac.cir`（`.ac dec 100 10 10Meg`）与 `sim_tran.cir`（`.tran 1u 3m`，`SIN(0 1 1k)`）；C1 双单元展开为 `XU1A`/`XU1B` 两个实例并共享 VCC/VEE |
| ngspice 冒烟（AC） | C1：`\|V(OUT)\|` = 3.981 @1 kHz、3.979 @100 kHz、3.775 @1 MHz（与手算 4.0× 及前期设计一致）；C2：0.879 @20 kHz（峰在 20 kHz 附近，对应待优化基线）；C3：0.990 @100 Hz、0.504 @1 kHz（Q=0.5）、0.010 @10 kHz |
| 测试 | `tests/test_w2.py` 12 项全过；`tests/test_w1.py` 7 项全过 |

> 说明：C3 为单位增益等元件 Sallen-Key，Q=0.5，`-3 dB` 在 0.6436·f0 ≈ 648 Hz（不是 f0 本身），已在 `case.json` 的 targets 中写明。

## W3 验证结果（2026-12-25，真实运行）

`sim <case>` = ngspice 批处理（`-b -o ngspice.log`，隐藏窗口）+ `wrdata` CSV + 指标函数 + 约束门禁。

| 案例 | 指标（实测） | 约束判定 |
|---|---|---|
| **C1** `c1_ne5532_amp` | `gain_1k` = 3.981（12.00 dB）、`bw3db` = 2.69 MHz、`vout_pp` = 7.963 V、`vout_offset` = −3.49 mV、`vout_clip` = 0 | **5/5 通过**（增益 3.8–4.2、带宽 ≥200 kHz、输出 7.6–8.4 V、失调 ≤50 mV、无削顶） |
| **C2** `c2_bpf_20k`（基线） | `f0` = 19952.6 Hz、`q` = 10.85、`peak_gain` = 0.891、`gain_20k` = 0.874、`gain_2k` = 0.00985、`gain_200k` = 0.00964 | **1/3 通过**：`f0` 通过；`q`（10.85 > 10.5）与 `gain_20k`（0.874 < 0.98）未过 → W4 优化目标 |
| **C3** `c3_sk_lpf_1k` | `fc_3db` = 648.4 Hz、`gain_100` = 0.990、`gain_1k` = 0.504、`gain_10k` = 0.0100 | **2/2 通过**（fc 615–680 Hz、通带 0.95–1.05） |

- 每次运行在 `runs/sim/<case>_<ts>/` 留证：`netlist.cir`、`ngspice.log`、`ac.csv`、`tran.csv`、`metrics.json`；基线结果同步到 `cases/<id>/metrics.json`。
- 指标函数单元测试：用合成低通/正弦验证 `gain_at`、`db_at`、`fc_3db`、`pp`、`mean`、`clip_frac` 的数值正确性。
- 测试：`tests/test_w3.py` 7 项全过；`test_w1.py` 7 项、`test_w2.py` 12 项全过。

## 已知限制（W3 阶段）

- 优化、容差蒙特卡洛、回写复验、门禁回滚在 W4–W5 实现；
- 案例里的 NE5532 用行为级模型（GBW 10 MHz、SR 9 V/µs、Vos 0.5 mV、Rin 30 kΩ、Rout 30 Ω、摆幅裕量 1.5 V），不等同于厂商 SPICE 模型；
- 器件来自立创商城库，具体料号见各案例 `bom.csv`（含 1% 电阻、C0G 电容）；
- `sim_ac.cir` / `sim_tran.cir` 里的 `.include` 是生成时的绝对路径，换机器/换目录后需重新执行 `spice` / `sim` 生成；
- W3 起依赖 `numpy`（指标计算与 CSV 解析）。

## 许可

MIT，见 [`LICENSE`](LICENSE)。第三方依赖（嘉立创EDA 专业版、ngspice）按其自身许可使用，不修改其源码。
