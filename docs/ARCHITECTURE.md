# 架构与流程

> 图片由 `scripts/draw_diagrams.py` 生成（matplotlib），源码即本文的 mermaid 图。

## 1. 架构总览

![架构总览](architecture.png)

```mermaid
flowchart TB
    subgraph L1["Agent 接入层"]
        A1["AI 宿主 / 模型<br/>WorkBuddy · DeepSeek · Qwen · …"]
        A2["命令行 CLI<br/>python -m lceda_sim_agent"]
        A3["YAML 流程引擎 flow.py<br/>模板 · 审批 · 门禁 · 回滚 · 事件"]
    end
    subgraph L2["引擎层"]
        E1["lceda.py 桥接<br/>open/invoke/save"]
        E2["netlist.py / models.py<br/>Protel2→IR · 模型映射"]
        E3["spice.py<br/>IR→ngspice 网表"]
        E4["runner.py / measure.py<br/>ngspice 批处理 · 指标"]
    end
    subgraph L3["工具层"]
        T1["simrun.py 门禁"]
        T2["optimize.py<br/>Nelder-Mead + E96"]
        T3["mc.py<br/>蒙特卡洛 + 敏感度"]
        T4["apply.py<br/>快照/回滚 · 回写 Value"]
    end
    subgraph L4["数据与证据"]
        D1["嘉立创EDA 工程 .eprj3<br/>C1/C2/C3"]
        D2["cases/<br/>IR·mapping·spec·metrics·opt·mc·verify·报告"]
        D3["runs/<br/>sim·opt·mc·snapshots·flows"]
    end
    A1 --> A2
    A1 --> A3
    A3 --> A2
    A2 --> E1 & E2 & E3 & E4
    A3 --> E4
    E1 & E2 & E3 & E4 --> T1 & T2 & T3 & T4
    T1 & T2 & T3 & T4 --> D1 & D2 & D3
    T4 -. "门禁失败/异常 → 回滚到快照" .-> T1
```

## 2. 核心闭环流程（C2）

![C2 闭环流程](flow.png)

```mermaid
flowchart LR
    S1["snap 快照<br/>sha256 清单"] --> S2["base 基线仿真<br/>f0 19793.2 · Q 9.437 · gain 0.884（0/3）"]
    S2 --> S3["opt 优化（E96）<br/>R5 75k · R7 357 · R6 169k"]
    S3 --> S4["apply 审批 → 回写<br/>waiting_approval → resume"]
    S4 --> S5["verify 复验（门禁）<br/>重新导网表+仿真 · 偏差 0.00e+00 · 3/3"]
    S5 --> S6["report 报告<br/>reports/*.md"]
    S5 -. "门禁失败 / 异常" .-> RB["on_fail: rollback<br/>恢复快照 · checksum_match=true"]
    RB -.-> S1
```

## 3. 模块职责

| 模块 | 输入 | 输出 | 说明 |
|---|---|---|---|
| `lceda.py` | `lceda-pro` CLI | session / JSON / 网表 / BOM | 只经 API 操作 `.eprj3`，headless、不弹窗、退出清理会话 |
| `netlist.py` | Protel 2.0 网表 | `circuit_ir.json` | 器件块状态机解析；阻容值解析（`10kΩ`→10000） |
| `models.py` | IR 器件 | `mapping.json` | LCSC/MPN/封装 → SPICE 模型；未识别显式告警 |
| `spice.py` | IR + mapping | ngspice 网表 | 多单元运放展开；`.control` + `wrdata` |
| `runner.py` / `measure.py` | ngspice 网表 | CSV + 指标 | 批处理（隐藏窗口）、AC/TRAN 指标函数 |
| `simrun.py` | 基线或给定网表 | `metrics` / 约束判定 | 基线体检与回写后复验共用 |
| `optimize.py` | `opt_spec.json` | `opt.json` | Nelder-Mead（log 参数）+ E96 网格搜索；轨迹/评估次数 |
| `mc.py` | `mc_spec.json` | `mc.json` / `mc.md` | 蒙特卡洛（种子可复现）+ 单因素敏感度 |
| `apply.py` | 参数 dict | 工程回写 + 网表 | 快照/回滚（sha256）、`otherProperty["Value"]` 写回 |
| `flow.py` | `flows/*.yaml` | `runs/flows/<run_id>/` | 模板、审批、门禁、回滚、事件日志、`dry-run` |

## 4. 文件协议（人/AI 都能直接读）

- `cases/<id>/case.json`：器件清单（位号/立创编号/坐标/单元）+ 网络表 + 目标；
- `cases/<id>/spec.json`：测量项与约束表达式（可选 `ac_cmd` 扫频）；
- `cases/<id>/opt_spec.json` / `mc_spec.json`：优化/容差配置；
- 产物：`netlist.net`、`bom.csv`、`circuit_ir.json`、`mapping.json`、`sim_*.cir`、`metrics.json`、`opt.json`、`mc.json`、`verify.json`、`netlist_verified.net`、`reports/*.md`；
- 运行留证：`runs/sim|opt|mc/<case>_<ts>/`、`runs/snapshots/<case>_<ts>[_tag]/`、`runs/flows/<flow>_<ts>/{state.json,events.jsonl,steps/*.json}`。
