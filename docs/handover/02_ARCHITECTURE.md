# 02 · Agent 总架构与流程框图

> 本文件用框图 + 契约表描述「自然语言 → 可制造 PCB 制造包」的完整运行流程、状态机、进程拓扑与数据流。所有 Mermaid 图均可在支持 Mermaid 的 Markdown 查看器直接渲染。

---

## 1. 总运行流程（端到端）

```mermaid
flowchart TD
    U["用户输入自然语言需求<br/>(Web / CLI / MCP)"] --> E["入口层<br/>web/server.py · cli.py · mcp_server.py"]
    E --> R["run_agent(requirement, design=auto|force|off)<br/>创建 runs/agent/agent_<ts>/ 与 state.json"]

    R --> D{"design 模式?"}
    D -- "off（旧内置模板，兼容）" --> RQ["reqspec.parse_requirement<br/>规则/LLM 选 C1/C2/C3 模板 → spec"]
    D -- "auto / force" --> TC["template_cache.match(requirement)<br/>Dice 相似度 ≥0.55?"]

    TC -- "命中且数字目标一致" --> REUSE["tc.reuse(tpl)<br/>直接跑缓存案例仿真（不调 LLM）"]
    TC -- "命中但数字不同" --> SEED["tc.seed_design(tpl)<br/>带模板种子改写"]
    TC -- "未命中 / force" --> FREE["design_case(requirement)<br/>LLM 自由设计"]
    SEED --> FREE
    REUSE --> SPEC
    FREE --> LOOP["迭代（≤5 轮）<br/>LLM → _sanitize → resolve_parts(LCSC校验/搜索)<br/>→ synthetic_netlist → ngspice 仿真 + 约束"]
    LOOP -- "约束未过" --> FB["_diagnose_hints + _netlist_hints<br/>结构化反馈给 LLM"] --> LOOP
    LOOP -- "约束通过" --> BUILD["build_case_project<br/>立创EDA 真实建图: 放置/连线/NC/ERC/导出网表+BOM"]
    BUILD --> REAL["真实网表复验（ngspice）"]
    REAL -- "未过" --> FB
    REAL -- "通过" --> SPEC["[spec] 读取/生成 spec.json<br/>约束/激励/分析/模型"]

    RQ --> SPEC
    SPEC --> SIM["[sim_base] run_sim_case<br/>ngspice AC/TRAN → metrics + constraints"]
    SIM --> OPT{"基线未过且有 opt_spec?"}
    OPT -- "是（仅旧模板）" --> OPTS["[optimize] + [sim_opt]"]
    OPT -- "否" --> REPORT
    OPTS --> REPORT["[report] _build_report<br/>图表 + 原理图PNG + BOM + 注意事项 → report.md/html"]
    REPORT --> WAIT["status = waiting_approval<br/>事件 waiting_approval<br/>Web/CLI 展示报告 + 审批按钮"]

    WAIT --> DEC{"用户决策"}
    DEC -- "reject 不保存" --> REJ["status = rejected（不写回、不出板）"]
    DEC -- "approve 可用" --> TPL["template_cache.save_from_state<br/>提炼模板存入 designs_cache/"]
    TPL --> APPLY["[apply] 回写最佳参数到原理图（若优化过）<br/>重导 BOM"]
    APPLY --> VERIFY["[verify] 重导真实网表 + 仿真<br/>与预测偏差比对（容差 1%）"]
    VERIFY --> PCB{"case.board 已定义?"}
    PCB -- "否（自由设计案例）" --> GEN["pcb_from_project(eprj, locked_positions=layout.json)<br/>自动配封装→同步→自动布局+规则布局→板框→安装孔→布线重试→DRC→Gerber/BOM/坐标/PNG→inspect"]
    PCB -- "是（C1/C2/C3 固定板）" --> FIX["pcb_build(case)<br/>prep/place/route/export"]
    GEN --> PACK["[final_report] pack_fab<br/>归档 fab/ + 打 zip + 制造包清单"]
    FIX --> PACK
    PACK --> DFM["dfm.run_checks<br/>18 项下单前 DFM 自检 → fab/dfm_report.{json,md}"]
    DFM --> FINAL["_build_report（含第 8 节制造文件 + 第 9 节 DFM）<br/>attach_fab_report（最终报告回写 zip）<br/>归档 cases/<id>/reports/<run_id>/"]
    FINAL --> DONE["status = done"]
```

---

## 2. 运行状态机

```mermaid
stateDiagram-v2
    [*] --> running: run_agent 创建 run
    running --> waiting_approval: report 步骤完成
    running --> failed: 任一步骤抛错（state.error）
    waiting_approval --> rejected: resume_agent(approve=False)
    waiting_approval --> running: resume_agent(approve=True)
    running --> done: final_report 完成
    failed --> running: resume_agent 恢复（重跑未完成步骤）
    done --> [*]
    rejected --> [*]
```

- `state.json` 关键字段：`run_id, status, pending, requirement, case, title, source, model, params, description, cautions, optimized, steps{step:{status,seconds,error}}, base{metrics,constraints,passed,run_dir}, after, opt, verify, pcb, dfm, design, design_iterations, designed, template_used, template_saved, design_cache_score, report_md, assets, error, dir, started`。
- 事件流：`events.jsonl`（`step_start/step_ok/step_failed/waiting_approval/done/failed/log`），Web 轮询 `/api/run/<id>` 读取。
- 恢复：`resume_agent` 对 `running/failed` 会从第一个未 `ok` 的步骤（`apply/verify/pcb/final_report`）重跑。

---

## 3. 进程与外部依赖拓扑

```mermaid
flowchart LR
    subgraph Clients["调用方"]
        WUI["Web 浏览器<br/>web/index.html + app.js"]
        CLI["CLI<br/>python -m lceda_sim_agent ..."]
        MCPC["WorkBuddy / MCP Client"]
    end
    subgraph Server["本地服务进程"]
        WS["web/server.py<br/>HTTP :8765（线程跑 run/approve/pcb）"]
        MCP["mcp_server.py<br/>stdio JSON-RPC（16 工具）"]
    end
    subgraph Core["Python 核心（src/lceda_sim_agent）"]
        AF["agentflow 编排"]
        DF["designflow 设计"]
        SIM["simrun/engine/runner/measure"]
        PCB["pcb + dfm"]
        RPT["report + charts"]
        BR["lceda.py 桥接"]
    end
    subgraph Ext["本机外部程序"]
        LC["lceda-pro.exe（嘉立创EDA 专业版 4.1.140）<br/>open --headless / invoke --code-file"]
        NG["ngspice（config.local.json 指定）"]
        LLM["LLM API（DeepSeek 等，OpenAI 兼容）"]
    end
    WUI --> WS
    CLI --> Core
    MCPC --> MCP --> CLI
    WS --> AF
    AF --> DF & SIM & PCB & RPT
    DF --> BR
    PCB --> BR
    BR --> LC
    SIM --> NG
    DF --> LLM
    RPT --> WUI
```

- **lceda-pro 会话**：每次操作 `open`（headless）→ `activate/invoke_file(js)` → `close(destroy=True)`；JS 通过 `eda.*` API 操作工程。**注意**：不要并发开多个 lceda 会话操作同一工程；异常退出会留下 `lceda-pro.exe` 孤儿进程，需要时手动清理。
- **Web 服务**：静态文件每次请求读盘（改 `web/*` 只需刷新）；`server.py`/Python 模块改动需重启服务。

---

## 4. 目录与产物数据流

```
runs/agent/<run_id>/
├─ state.json              运行状态（唯一真源，_public() 裁剪后给 UI/CLI）
├─ events.jsonl            步骤/日志事件
├─ spec.json               （旧模板）本次 spec；自由设计时指向 cases/<case>/spec.json
├─ design.json             自由设计结果（parts/nets/iterations/design_warnings/estimate）
├─ report.md / report.html / report_info.json   技术报告（最终版含第 7/8/9 节）
├─ verify.json            回写复验结果
├─ pcb.json               PCB 构建结果（含 inspect/layout_rules/attempts/mounting_holes/fab_manifest）
├─ dfm_report.json        下单前自检结果（同时写入 fab/）
├─ assets/                图表 png、schematic.png、pcb.png
└─ fab/                   制造包归档（Gerber zip、BOM.xlsx、positions.csv、pcb.png、netlist.net、
                          schematic.png、report.md、pcb.json、制造说明.txt、fab_manifest.json、dfm_report.*）
└─ <case>_fab_package.zip 全部制造包文件的交付 zip
```

```
cases/<case>/             case.json（器件/网表/板框布局）、spec.json、netlist.net、bom.csv、build.json、
                          layout.json（锁定布局）、project/（.eprj3 镜像）、reports/<run_id>/（报告+制造包副本）
designs_cache/<tpl_id>.json  模板缓存（requirement/keywords/numbers/design/spec/case/uses）
runs/sim/<case>_<ts>_<tag>/  每次仿真：netlist.cir、ngspice.log、ac.csv、tran.csv、metrics.json
runs/pcb/<run_id>_pcb/       PCB 构建原始输出（fab_dir 会归档到 run/fab）
runs/regression/summary.{json,md}   回归结果
runs/model_compare/summary.{json,md} 多模型对比
```

---

## 5. 阶段输入/输出契约（改代码前必看）

| 步骤（state.steps key） | 入口函数 | 输入 | 输出（写入 state/磁盘） | 失败影响 |
|---|---|---|---|---|
| `design` | `designflow.design_case` / `template_cache.reuse` | requirement、cases_dir、runs_dir、seed? | `state.case/title/source/model/description/cautions/spec_path/design/design_iterations/template_used/design_cache_score`；`cases/auto_<slug>/`（case.json/spec.json/netlist.net/bom.csv/project） | 整个 run failed（不产生半成品案例目录） |
| `spec` | `agentflow.do_spec` | `state.spec_path` 或旧模板解析 | `spec.json`、`state.case/title/source/params/description/topology/cautions` | failed |
| `sim_base` | `simrun.run_sim_case` | case_id、spec_name、netlist_text? | `state.base{metrics,constraints,passed,run_dir}`；`runs/sim/.../metrics.json` | failed |
| `optimize` / `sim_opt` | `optimize.run_optimize`（仅旧模板 opt_spec） | opt_spec | `state.opt`、`state.after`、`state.optimized` | failed |
| `report` | `agentflow._build_report` | state.base/after、spec、BOM、原理图 PNG | `report.md/html`、`report_info.json`、`state.assets/report_md`；状态 → `waiting_approval` | failed |
| `apply` | `apply.apply_values` | `state.opt.best_params`（无优化则跳过） | `state.bom_path`（回写后 BOM） | failed |
| `verify` | `agentflow.do_verify` | 重导真实网表 + spec | `verify.json`、`state.verify{passed,metrics,deviations,max_deviation}` | failed |
| `pcb` | `pcb.pcb_from_project`（无 board）/ `pcb.pcb_build`（有 board） | eprj、locked_positions（layout.json） | `pcb.json`、`state.pcb{passed,drc_passed,files,fab_zip,fab_dir,inspect,attempts,layout_rules,mounting_holes}` | failed（或 `footprint_blocked` 时 passed=False 但步骤 ok） |
| `final_report` | `agentflow.do_final` | state.pcb、report.md | `state.pcb`（补 fab_manifest/fab_zip）、`state.dfm`、最终 `report.md`、制造包 zip、`cases/<id>/reports/<run_id>/` | failed |
| （入口）`web /api/pcb` | `pcb.pcb_from_project`（线程任务） | project、auto_footprint、footprint_map | `runs/pcb/<jid>/pcb.json`、`/api/pcb/<jid>` 轮询 | job status=failed/blocked |

**统一约束**：
- `cases_dir/runs_dir/spec_path` 一律 `abspath`（历史坑：相对路径拼两次）。
- `state.json` 由 `_save(run_dir, state)` 每步落盘；`_public(state)` 只暴露白名单字段（不含大对象 `design`）。
- 报告/制造包/DFM 的顺序固定：`pack_fab`（初版，含旧 report.md）→ `dfm.run_checks` → `_build_report`（含 DFM）→ `attach_fab_report`（最终 report 写回 fab 并重打 zip + 收录 dfm 文件）。

---

## 6. 自由设计迭代环（design 步骤内部）

```mermaid
flowchart TD
    A["messages = system(SYSTEM_PROMPT+EXAMPLE) + user(需求) [+ seed 模板]"] --> B["_chat_json(messages)<br/>OpenAI 兼容 /chat/completions<br/>response_format=json_object, max_tokens=6000"]
    B --> C["_sanitize(obj, requirement)<br/>校验 parts/nets/sources/analyses/measures/constraints/models<br/>默认封装 0603、生成 design_warnings、estimate"]
    C -- "schema 错误" --> FB["追加 assistant + user(错误/诊断)"] --> B
    C --> D["resolve_parts(parts)<br/>LLM 给的 lcsc → probe_lcsc.js 校验<br/>无效/缺失 → probe_search.js 搜索 + 打分选型<br/>记录 lcsc_source=llm/builtin/search"]
    D -- "仍有 unresolved" --> FB
    D --> E["synthetic_netlist(parts, nets)<br/>→ run_sim_case（ngspice）"]
    E --> F{"全部约束通过?"}
    F -- "否" --> G["_diagnose_hints(metrics,constraints)<br/>+ _netlist_hints(obj)<br/>+ _feedback(it, metrics, constraints, error)"]
    G --> FB
    F -- "是" --> H["build_case_project(case)<br/>立创EDA 建图 + 导出 netlist/BOM"]
    H --> I["run_sim_case(真实网表)"]
    I -- "通过" --> OK["final_obj → 写 design.json / 返回结果"]
    I -- "未过" --> G
    OK --> J["agentflow 后续步骤"]
```
