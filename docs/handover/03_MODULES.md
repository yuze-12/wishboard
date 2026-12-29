# 03 · 功能模块清单与逐模块架构框图

> 共 11 个模块。每个模块包含：**职责 / 内部组成 / 架构框图 / 上下游交互 / 关键文件与接口 / 注意事项**。
> 新 AI 改某模块前先读对应小节，框图即模块级“地图”。

## 模块总表

| 编号 | 模块 | 核心文件 | 一句话职责 |
|---|---|---|---|
| M0 | 入口与配置层 | `cli.py`、`web/server.py`、`mcp_server.py`、`reqspec.available_provider`、`config.local.json` | 解析命令/HTTP/MCP 请求，读取 LLM/ngspice 配置，调度核心流程 |
| M1 | 需求解析与模板缓存 | `reqspec.py`、`template_cache.py` | 旧模板兼容解析；自由设计模板缓存匹配/复用/改写种子/保存 |
| M2 | 自由设计引擎 | `designflow.py`、`js/probe_lcsc.js`、`js/probe_search.js`、`js/place_components.js`、`wire_nets.js`、`nc_pins.js`、`check_erc.js`、`create_project.js`、`clear_schematic.js`、`export_netlist.js`、`export_bom.js` | 需求→电路设计 JSON→仿真迭代→真实建图→诊断修复 |
| M3 | LCEDA 桥接层 | `lceda.py`、`apply.py`、`js/export_sch_png.js`、`js/activate_schematic.js`、`save.js` 等 | 封装 `lceda-pro` CLI 的 open/invoke/close；回写器件值/导出网表 |
| M4 | 网表/IR/模型/仿真层 | `netlist.py`、`models.py`、`spice.py`、`runner.py`、`engine.py`、`measure.py`、`simrun.py`、`optimize.py`、`mc.py`、`models/*.lib` | 网表→IR→SPICE 模型→ngspice→指标/约束；优化与蒙特卡洛 |
| M5 | Agent 流程编排 | `agentflow.py`、`util.py` | 步骤编排、审批/恢复、状态/事件、报告与最终归档 |
| M6 | 报告与图表 | `report.py`、`charts.py`、`js/export_sch_png.js` | Markdown/HTML 技术报告（含第 8/9 节）、Bode/瞬态/对比/轨迹图 |
| M7 | PCB 出板与布局布线 | `pcb.py`、`js/sch_footprint.js`、`pcb_auto.js`、`pcb_route.js`、`pcb_export.js`、`pcb_prep.js`、`pcb_place.js`、`pcb_inspect.js`、`pcb_mounting_holes.js` | 自动配封装、布局规则、板框、安装孔、布线重试、DRC、导出 |
| M8 | 制造包与 DFM 自检 | `pcb.py::pack_fab/attach_fab_report`、`dfm.py` | 制造包归档/zip/清单；18 项下单前 DFM 检查与报告 |
| M9 | Web UI | `web/server.py`、`web/index.html`、`web/app.js`、`web/style.css` | 单页交互：需求、生成历史手风琴、审批、DFM 卡片、下载、任意工程出板 |
| M10 | 工具化/测试/回归 | `mcp_server.py`、`scripts/regression.py`、`scripts/model_compare.py`、`scripts/smoke_mcp.py`、`tests/` | MCP 16 工具、回归集、多模型对比、测试保障 |

---

## M0 · 入口与配置层

**职责**：为 Web / CLI / MCP 三个入口提供统一调用面；管理 LLM provider 与 ngspice 路径配置；处理并发运行锁、任务轮询与静态文件服务。

```mermaid
flowchart LR
    subgraph Entry["三个入口"]
        CLI["cli.py<br/>argparse 子命令<br/>doctor/search/build/inspect/ir/map/spice/sim/<br/>optimize/montecarlo/agent/pcb-project/pcb/flow"]
        WEB["web/server.py<br/>ThreadingHTTPServer :8765<br/>GET / · /static/* · /api/bootstrap · /api/runs · /api/run/<id><br/>GET /api/asset/<run>/<path> · /api/pcb/<jid> · /api/file<br/>POST /api/run · /api/approve · /api/pcb"]
        MCP["mcp_server.py<br/>stdio JSON-RPC，16 工具<br/>sim_guide/list_cases/case_info/sim_*/lceda_*/pcb_*"]
    end
    CFG["reqspec.available_provider()<br/>优先 config.local.json 的 llm{provider,api_key,model}<br/>否则环境变量 DEEPSEEK_API_KEY 等"]
    subgraph Core["核心调用"]
        AF["agentflow.run_agent / resume_agent / status_agent / list_agent_runs"]
        PCB["pcb.pcb_from_project"]
    end
    CLI --> AF
    CLI --> PCB
    WEB --> AF
    WEB --> PCB
    MCP -- "subprocess: python -m lceda_sim_agent ..." --> CLI
    AF --> CFG
    CFG --> LLM["LLM API"]
    WEB --> FS["磁盘: runs/ · cases/ · designs_cache/ · web/"]
    AF --> FS
```

- **上游**：用户/浏览器/WorkBuddy MCP 客户端。
- **下游**：`agentflow`、`pcb`、`lceda`、`dfm`、`template_cache`。
- **关键接口**：
  - `POST /api/run {requirement, force_design?}` → `{run_id}`，后台线程 `run_agent(..., design=auto|force)`；`case in reqspec.TEMPLATES` 时 `design=off`。
  - `POST /api/approve {run_id, approve}` → 后台线程 `resume_agent`。
  - `POST /api/pcb {project, auto_footprint?, footprint_map?}` → `{job_id}`；`/api/pcb/<job_id>` 轮询。
  - CLI `agent run/resume/status/list`，`--design auto|force|off`，`--auto-approve`，`--json`。
- **注意**：`config.local.json` 已 gitignore；不要提交 key。`/api/run/<id>` 只读磁盘不调 LLM。Web 静态文件按请求读盘，改前端只需刷新；改 `server.py` 需重启进程。

---

## M1 · 需求解析与模板缓存

**职责**：① `--design off` 兼容旧内置模板（C1/C2/C3）解析需求；② 自由设计默认路径的模板缓存：把用户确认过的设计存为模板，后续同/近需求复用或改写。

```mermaid
flowchart TD
    REQ["requirement 文本"] --> SPLIT{"调用方"}
    SPLIT -- "design=off / case_hint" --> RS["reqspec.parse_requirement<br/>规则关键词优先（_rule_parse）<br/>否则 LLM 提示返回 template+params<br/>无匹配抛 NoTemplateError"]
    RS --> SPEC1["reqspec.build_spec → spec.json"]
    SPLIT -- "design=auto/force" --> MATCH["template_cache.match(requirement, min_score=0.55)<br/>_tokens: 英文词+数字+中文二元组；Dice 相似度"]
    MATCH -- "无命中/低分" --> NONE["design_case 自由设计"]
    MATCH -- "命中 tpl" --> SAME{"same_targets(requirement, tpl)<br/>数字目标列表一致?"}
    SAME -- "是" --> REUSE["reuse(tpl, cases_dir, runs_dir)<br/>直接跑缓存案例 sim；返回 {reused:True, template,...}（不调 LLM）"]
    SAME -- "否" --> SEED["seed_design(tpl)（去掉 lcsc）<br/>design_case(seed=..., seed_id=tpl.id)<br/>→ based_on=tpl.id"]
    APPROVE["resume_agent(approve=True)"] --> SAVE["template_cache.save_from_state(state, cases_dir)<br/>requirement/keywords/numbers/design/spec/case/uses<br/>_find_by_case upsert → designs_cache/<tpl_id>.json"]
    REUSE --> AF["返回 agentflow.design 步骤"]
    NONE --> AF
    SEED --> AF
    SAVE --> CACHE["designs_cache/*.json"]
    CACHE --> MATCH
```

- **上游**：`agentflow.do_design`（auto/force）、`reqspec`（off）。
- **下游**：`designflow.design_case`、`simrun.run_sim_case`、`agentflow.resume_agent`。
- **关键文件/字段**：`reqspec.TEMPLATES`、`NO_TEMPLATE_MSG`；模板 JSON：`{id, requirement, title, keywords, numbers, design, spec, case, uses, created/updated}`。
- **注意**：案例目录名冲突自动加 `_2/_3` 后缀（不覆盖缓存引用案例）；`--design force` 忽略缓存；匹配阈值 0.55 是经验值，调低会误复用、调高会多调 LLM。

---

## M2 · 自由设计引擎

**职责**：把自然语言变成可仿真、可建图、可出板的电路设计；通过仿真反馈迭代到达标；在立创EDA 中真实建图并复验。

```mermaid
flowchart TD
    subgraph DF["designflow.py"]
        P0["SYSTEM_PROMPT + EXAMPLE<br/>器件/网表/激励/指标/约束/模型/降额规则"]
        CHAT["_chat_json(messages)<br/>OpenAI 兼容，temperature 0.2，max_tokens 6000<br/>response_format=json_object（400 自动去掉重试）"]
        SAN["_sanitize(obj, req)<br/>_kind_of / 去重 ref / 默认封装 0603<br/>design_warnings（封装/custom search/器件>25/面积/耐压）<br/>estimate（器件数/面积/供电电压）<br/>device_models 内联 .subckt"]
        RES["resolve_parts(parts)<br/>1) LLM lcsc → probe_lcsc.js 校验（存在+封装）<br/>2) opamp 内置 KNOWN_OPAMPS（NE5532/TL072/OP07）<br/>3) R/C/L → probe_search.js 搜 '值 封装'<br/>4) custom → search 词<br/>_candidate_score 打分选型"]
        NET["synthetic_netlist(parts, nets)<br/>Protel2 风格网表"]
        SIM["run_sim_case（ngspice）"]
        DIAG["_diagnose_hints：<br/>饱和/恒零/TRAN窗口/RC/fc公式/gain正幅度/vout_pp -3dB<br/>_netlist_hints：<br/>短路/悬空/无负反馈/双运放第二级未接前级"]
        BLD["build_case_project(case)<br/>create_project 或 clear_schematic<br/>→ place_components（多单元显式 unit）<br/>→ wire_nets → nc_pins → save → check_erc<br/>→ export_netlist + export_bom → 镜像 project/"]
        LOOP["for it in 1..max_iter(默认5)"] --> CHAT --> SAN --> RES --> NET --> SIM
        SIM -- "未过" --> DIAG --> FB["_feedback：失败约束+指标+提示"] --> LOOP
        SIM -- "通过" --> BLD --> REAL["真实网表 run_sim_case"]
        REAL -- "通过" --> OUT["design.json / 返回 {case,title,iterations,parts,design_warnings,estimate,...}"]
        REAL -- "未过" --> DIAG
    end
```

- **上游**：`agentflow.do_design`、`template_cache`（seed）、`reqspec.available_provider()`。
- **下游**：`simrun`、`lceda`（JS 注入）、`apply.eprj_path`、`agentflow`。
- **关键约定**：
  - 案例目录 `cases/auto_<slug>/`（冲突加 `_2`），包含 `case.json`（parts 已 `_expand_placements` 展开双运放 unit 1/2）、`spec.json`、`netlist.net`、`bom.csv`、`build.json`、`project/`。
  - 失败时清理本次新建的案例目录；不留下半成品。
  - 设计 JSON 结构：`{name,title,description,requirements,cautions,parts,nets,sources,analyses,measures,constraints,models?,ac_cmd?,tran_cmd?}`。
- **注意**：
  - 单电源电路必须隔直+偏置（提示词+诊断）；反相放大 `gain_at` 返回正幅度（-10 倍实测 +10），约束写 `abs(gain_1k - 10)`；Sallen-Key 公式与 `C1≈2·C2`（Q≈0.707）；TRAN window 取整数周期。
  - 多单元运放放置必须显式 `"unit": 1/2`，否则 LCEDA 报 `getState_ComponentType`。
  - 非标值（如 7.96nF）搜不到 → 提示词要求 E24/E96 或串并联合成。
  - `resolve_parts` 对 LLM 直接给的无効 LCSC 会回退搜索并记录 `lcsc_invalid`。

---

## M3 · LCEDA 桥接层

**职责**：封装 `lceda-pro.exe` 命令行（open/invoke/close/doctor/search）与注入 JS 的执行；提供回写器件值、导出网表/ERC 等高层操作。

```mermaid
flowchart LR
    PY["lceda.py · Lceda 类<br/>find_cli()（LCEDA_CLI 或默认路径）<br/>open(path, headless) → sessionId<br/>invoke/invoke_file(session, js, args, timeout_ms)<br/>close(session, destroy=True)<br/>parse_json（剥离 Electron 噪声）"] --> CLI["lceda-pro.exe<br/>open --path ... [--headless]<br/>invoke --session S --code-file js --args JSON --timeout ms<br/>session close --destroy"]
    CLI --> EDA["编辑器内 JS 上下文<br/>eda.dmt_* / eda.sch_* / eda.lib_* / eda.pcb_* / eda.sys_*"]
    EDA --> JS1["建图类: create_project / clear_schematic / place_components / wire_nets / nc_pins / check_erc / export_netlist / export_bom / export_sch_png / save / activate_schematic"]
    EDA --> JS2["库/探测: probe_search / probe_lcsc / sch_footprint"]
    EDA --> JS3["PCB: pcb_auto / pcb_route / pcb_export / pcb_prep / pcb_place / pcb_inspect / pcb_mounting_holes"]
    APPLY["apply.py<br/>eprj_path(case) / project_dir(case)<br/>apply_values(case, params)（改 Value）<br/>export_netlist(case)"] --> PY
```

- **上游**：`designflow`（建图/探测）、`pcb`（全部 PCB 阶段）、`apply`、`agentflow`（原理图 PNG、BOM 重导）。
- **下游**：`lceda-pro.exe` → 立创EDA 专业版。
- **接口**：`invoke_file(session, "xxx.js", args)` 返回 JS 的 `return` 值（`{ok,value}` 中 value）；JS 里通过 `__CLI__.args` 取参数，`return` 返回 JSON。
- **注意**：
  - 失败抛 `LcedaError`，错误信息常含 `invoke failed: {...}`。
  - 打开已有工程后需 `activate(sid)` 激活原理图页才能操作 sch；PCB 操作需 `openDocument(pcbUuid)` + `waitForDocumentReady`（见 `pcb_auto.js` 模板）。
  - 每次调用后务必 `close(sid, destroy=True)`；进程被杀/超时会留下 `lceda-pro.exe` 孤儿，会占用工程。

---

## M4 · 网表/IR/模型/仿真层

**职责**：把 LCEDA 导出的 Protel 网表（或合成网表）解析成统一 IR，映射到 SPICE 模型，生成 ngspice deck，运行 AC/TRAN，计算指标并评估约束；旧模板路径还提供 E96 优化与蒙特卡洛。

```mermaid
flowchart LR
    NL["netlist.net / synthetic text"] --> IR["netlist.build_ir → circuit_ir.json<br/>components[{ref,mpn,lcsc,footprint,value,description}]<br/>nets{pin→net}"]
    IR --> MAP["models.map_ir(ir, device_models)<br/>R/C/L → R/C/L 值；NE5532/TL072 → opamp_dual；OP07 → opamp_single<br/>custom → subckt（pin_order）；未识别 → unmapped"]
    MAP --> SP["spice.generate_deck(ir, mapping, analysis, out_csv, vectors, sources, ac_cmd/tran_cmd)<br/>内置 models/opamp.lib + discrete.lib；subckt 写临时 lib include"]
    SP --> RUN["runner/engine 调 ngspice（config.local.json 路径）<br/>输出 ac.csv / tran.csv / ngspice.log"]
    RUN --> MEAS["measure 计算 metrics（gain_at/db_at/phase_at/peak_gain/fc_3db/bw3db/<br/>value_at/mean/rms/pp/amplitude/min/max/clip_frac）"]
    MEAS --> CONS["约束求值（Python 表达式，安全 eval）<br/>metrics.json{metrics,constraints,passed,run_dir}"]
    IR --> OPT["optimize.py：模式搜索 + E96 吸附（旧模板 opt_spec）"]
    IR --> MC["mc.py：容差蒙特卡洛 + 敏感度（C3）"]
    CONS --> SIMRUN["simrun.run_sim_case(case_id, cases_dir, runs_dir, spec_name,<br/>params?, netlist_text?, tag?)"]
```

- **上游**：`designflow`（合成网表）、`agentflow`（sim_base/sim_opt/verify）、`flow.py`、`cli.py`。
- **下游**：ngspice；结果写 `runs/sim/<case>_<ts>_<tag>/`。
- **注意**：
  - `models.map_component` 的 `mpn` 为空时已回退 `value_raw`（修复 OP07 实网表 unmapped）。
  - 仿真模型为行为级（NE5532 GBW 10MHz/SR 9V/us/Vos 0.5mV；OP07 Vos 25uV；TL072 Vos 3mV），非厂商官方模型。
  - `spec.device_models` 结构 `{ref:{model,pins:[...],text:".subckt ..."}}`。
  - 新器件支持：在 `models.py` 加映射/模型或让 LLM 走 `kind=custom` + 内联 `.subckt`。

---

## M5 · Agent 流程编排

**职责**：一次 `agent run` 的完整状态机：步骤执行/计时/事件/落盘、审批等待与恢复、报告触发、PCB 与最终归档、公开状态裁剪。

```mermaid
flowchart TD
    RUN["run_agent(requirement, cases_dir, runs_dir, case_hint?, use_llm, log, run_id?, design=auto|force|off)"] --> INIT["创建 runs/agent/<run_id>/、state.json、events.jsonl"]
    INIT --> S0["step design（若 use_design）"]
    S0 --> S1["step spec"]
    S1 --> S2["step sim_base"]
    S2 --> S3{"基线未过且有 opt_spec?"}
    S3 -- "是" --> S3a["step optimize → step sim_opt"] --> S4
    S3 -- "否" --> S4["step report → status=waiting_approval<br/>_event(waiting_approval) → return _public(state)"]
    S4 -. "resume_agent(run_id, approve=True/False)" .-> RES["加载 state；若 status=running/failed 从首个未 ok 步骤恢复<br/>approve=False → rejected"]
    RES --> S5["step apply（回写 + 重导 BOM）"]
    S5 --> S6["step verify（重导网表 + 仿真 + 偏差）"]
    S6 --> S7["step pcb（generic 或 fixed board）"]
    S7 --> S8["step final_report（pack_fab → dfm.run_checks → _build_report → attach_fab_report → 归档副本）"]
    S8 --> DONE["status=done → _public(state)"]
    subgraph StepWrap["step(sid, fn) 包装器"]
        SW["state.steps[sid]=running → 执行 fn<br/>成功: status=ok, seconds, _summ(sid,res), _event(step_ok)<br/>异常: status=failed, error, state.status=failed, _event(step_failed)"]
    end
    S0 -.-> StepWrap
```

- **上游**：入口层（Web/CLI/MCP）。
- **下游**：`designflow/template_cache/reqspec`、`simrun`、`apply`、`pcb`、`dfm`、`report`、`charts`。
- **关键接口**：
  - `run_agent(...) -> _public(state)`（`waiting_approval` 或 `failed` 或 `done`）。
  - `resume_agent(run_id, cases_dir, runs_dir, approve=True, log=print) -> _public(state)`。
  - `status_agent(run_id, runs_dir)`、`list_agent_runs(runs_dir, limit)`。
  - `_public` 白名单字段（不含大 `design` 对象）：`run_id,status,pending,requirement,case,template,title,model,source,params,description,topology,cautions,optimized,steps,base,after,opt,verify,pcb,dfm,report_md,assets,error,dir,started,designed,design_iterations,template_used,template_saved,design_cache_score`。
- **注意**：审批门是产品设计（不自动跳过，除非 CLI `--auto-approve` 显式指定）；`_summ` 生成每步摘要（UI 执行流程显示）；`do_pcb` 在 generic 分支会读/写 `cases/<case>/layout.json` 实现布局锁定。

---

## M6 · 报告与图表

**职责**：生成技术报告（Markdown + HTML）、图表、报告信息 JSON；包含第 8 节制造文件清单与第 9 节下单前自检。

```mermaid
flowchart TD
    ST["state（base/after/opt/verify/pcb/dfm/cautions）"] --> BR["agentflow._build_report(run_dir, state, cases_dir)"]
    BR --> CH["charts.py<br/>bode_chart / tran_chart / compare_chart / trace_chart → assets/*.png"]
    BR --> SCH["export_schematic_png(case, assets/schematic.png)"]
    BR --> BOM["parse_bom(case/bom.csv 或 run_dir/bom_after.csv)<br/>+ bom_note（优化后回写提示）"]
    BR --> INFO["report_info.json"]
    INFO --> RPT["report.render(info) → report.md"]
    RPT --> HTML["report.md_to_html(md, asset_prefix?) → report.html"]
    RPT --> UI["Web /api/run/<id>：report_html 注入技术报告卡片"]
    RPT --> S9["第 9 节：dfm 表（类别/检查项/结果/说明）"]
    RPT --> CONC["结论与下一步（含 DFM 阻断/提醒结论）"]
```

- **上游**：`agentflow`（report / final_report）。
- **下游**：`report.md/html`、`assets/`、Web UI、`cases/<id>/reports/<run_id>/`。
- **注意**：
  - 报告第 8 节：PCB 板框/布线/DRC/制造包路径 + `fab_manifest` 文件表 + 打样说明。
  - 报告第 9 节：DFM 表；`dfm_report.md` 内容更全（含规则/工艺假设）。
  - 图片路径相对 `run_dir`（`assets/...`）；HTML 渲染时 Web 用 `/api/asset/<run_id>/` 前缀。

---

## M7 · PCB 出板与布局布线

**职责**：把原理图变成 PCB：自动配封装（阻塞门）、同步、自动布局+规则布局、板框、安装孔、布线重试、DRC、导出制造文件、几何采集。

```mermaid
flowchart TD
    IN["pcb_from_project(project, out_dir?, width_mm?, height_mm?, layout=auto,<br/>auto_footprint=True, footprint_map?, layout_rules=True,<br/>locked_positions?, mounting_holes=True, route_retries=3, ...)"] --> OPEN["resolve_project → Lceda.open(headless)"]
    OPEN --> BK["若 auto_footprint：备份工程到 out_dir/project_backup"]
    BK --> FP["sch_footprint.js<br/>只处理无封装器件（有位号）：<br/>LCSC/类别+值+封装+引脚数 → lib_Device.search → 过滤焊盘号覆盖/2脚2焊盘/类别值匹配 → 打分<br/>→ sys_DeviceStandardization.applyDevices（整组替换）<br/>→ 重读封装 + 前后网表对比 net_ok"]
    FP --> BLK{"有 unresolved/failed?"}
    BLK -- "是" --> STOP["footprint_blocked=True，error 点名，_finish 返回（不动 PCB）"]
    BLK -- "否" --> AUTO["pcb_auto.js<br/>importChanges(强制) → startAutoLayout → 质心 spread<br/>→ locked 位置覆盖 → 布局规则：去耦/旁路电容移近 IC 电源脚、连接器移最近板边<br/>→ bbox + 边距定板框（min 20×15mm）"]
    AUTO --> RT["pcb_route.js<br/>clearRouting → startAutoRouting(rules clearance/padClearance 10, edge 12)<br/>→ DRC check(+detailed violations)"]
    RT --> CHK{"DRC 通过?"}
    CHK -- "否且可重试" --> RETRY["重试矩阵：spread×1.35（带规则）→ spread×1.6（关规则、解锁定）<br/>保留违规最少；stages.attempts 记录"]
    RETRY --> CHK
    CHK -- "是/最终" --> MH["pcb_mounting_holes.js（DRC 通过时）<br/>空闲板角 NPTH 孔（3mm/内缩2.5mm/清距0.3mm）<br/>加孔后 DRC 失败自动删除回滚"]
    MH --> EXP["pcb_export.js<br/>Gerber zip / BOM.xlsx / positions.csv / pcb.png / 可选 3D.step"]
    EXP --> INS["pcb_inspect.js（同会话）<br/>板框 bbox、components、pads、vias、lines、pours、strings"]
    INS --> FIN["_finish：收集 files / pcb.json / passed / fab_zip（zip 含 pcb.json）"]
    FIN --> AG["agentflow.do_pcb：<br/>复制 pcb.png 到 run/assets<br/>保存 layout.json（成功后）<br/>写 run/pcb.json + state.pcb"]
```

- **上游**：`agentflow.do_pcb`、Web `/api/pcb`、CLI `pcb-project`、MCP `pcb_project`。
- **下游**：`lceda-pro`；产物 `runs/pcb/<run_id>_pcb/`（或 `--out`）、`state.pcb`。
- **关键字段**：`footprint{assigned,kept,unresolved,failed,warnings,error}`；`stages{footprint,auto,route,attempts,mounting_holes,export}`；`inspect{board,components,pads,vias,lines,pours,strings}`；`passed = error is None and drc_passed is True and files`。
- **注意**：
  - `sch_footprint.js` 会改原理图（整组替换器件），所以先备份；`footprint_map` 显式料号查不到 → `failed` 不回落。
  - 自动布局由 LCEDA 引擎给出（有随机性），所以需要重试矩阵；`layout.json` 锁定时直接覆盖坐标并跳过规则移动。
  - 布线默认规则 10/10/12 mil；过孔 0.3mm 孔/0.6mm 外径。
  - 安装孔创建后 `pcb_inspect` 才能看到（hole 数组 `['ROUND', 直径]`，已修复解析）。
  - `pcb_build`（有 board 的固定案例）走 `pcb_prep → pcb_place → pcb_route → pcb_export → pcb_inspect`，不使用自动布局/规则布局。

---

## M8 · 制造包与 DFM 自检

**职责**：把 PCB 产物归档为一个交付包；对制造文件与 PCB 几何做下单前确定性检查，结果进报告/UI/制造包。

```mermaid
flowchart TD
    PCB["state.pcb（fab_dir= rpcb/…）"] --> PACK["pcb.pack_fab(run_dir, case_id, pcb_res, cases_dir, report_md, schematic_png)<br/>rmtree run/fab → 复制 Gerber/BOM/positions/pcb.png/netlist/schematic/report<br/>→ 写 制造说明.txt、fab_manifest.json、pcb.json<br/>→ _write_fab_zip → <case>_fab_package.zip"]
    PACK --> DFM["dfm.run_checks(run_dir, case_id, pcb_res, cases_dir)<br/>evaluate(fab_dir, ...)"]
    subgraph DFMChecks["dfm.py 检查项（默认 JLC 1-2 层标准 + IPC-2221/2222 基线）"]
        C1["制造文件：Gerber zip 层齐全 GTL/GBL/GTS/GBS/GTO/GKO + DRL；BOM.xlsx 逐行位号/封装/立创料号；positions.csv UTF-16 解析与坐标；BOM↔坐标位号一致；netlist 器件块数；schematic/report/pcb.png"]
        C2["电气/几何：DRC；板框尺寸≥10×10mm；最小线宽≥0.15mm；过孔孔径≥0.3mm & 环宽≥0.1mm；插件孔径；铜皮/焊盘到板边≥0.3mm；贴片角度 0/90/180/270"]
        C3["可装配性/工艺假设：GND 铺铜（warn）；安装孔（有 NPTH 则 pass 否则 warn）；丝印 info；工艺假设 info"]
    end
    DFM --> DFMF["写 fab/dfm_report.json + fab/dfm_report.md + run/dfm_report.json<br/>返回 {summary{pass,warn,fail,info,blocked}, checks[]}"]
    DFMF --> RPT["_build_report → 报告第 9 节"]
    RPT --> ATT["pcb.attach_fab_report：最终 report.md 写入 fab/，更新 manifest（收录 dfm_report.*），重打 zip"]
    ATT --> UI["Web：st.dfm → 下单前自检卡片；下载区 8 个链接"]
```

- **上游**：`agentflow.do_final`。
- **下游**：`report.render`、`web/server.py`、`web/app.js`。
- **规则覆盖**：`dfm.DEFAULT_RULES`（`min_trace_mm 0.15`、`min_via_hole_mm 0.30`、`min_via_ring_mm 0.10`、`min_edge_clearance_mm 0.30`、`board_min_mm [10,10]`、`process` 文案）。
- **注意**：`attach_fab_report` 会把 `fab/` 目录里新出现的文件（如 dfm_report.*）自动补进 manifest 并重打 zip；新增 DFM 检查只需在 `evaluate()` 里 `add(id,label,status,detail,category)`；新增输出文件要同步 `_FAB_LABELS`。

---

## M9 · Web UI

**职责**：单页操作界面：输入需求、示例、忽略缓存、生成历史手风琴（最新展开/旧版两级折叠）、审批、DFM 卡片、报告与下载、任意工程出 PCB。

```mermaid
flowchart TD
    UI["web/index.html（单列：01 需求 → H 生成历史 → P 任意工程出 PCB）"] --> JS["web/app.js"]
    JS --> BOOT["init(): GET /api/bootstrap<br/>→ llm 状态、templates、examples、runs(200)"]
    JS --> RUN["startRun(): POST /api/run {requirement, force_design}<br/>→ 置顶新记录并轮询 pollRun(run_id)"]
    JS --> POLL["pollRun(run_id): GET /api/run/<id><br/>state + report_html + report_info + downloads<br/>→ renderBody/renderHistory/updateHeader"]
    JS --> APPR["approve(run_id, ok): POST /api/approve {run_id, approve}<br/>→ 继续轮询（apply/verify/pcb/final_report）"]
    JS --> HIST["renderHistory(): 最新版展开；旧版在下方「历史版本」组<br/>先展开标题列表，再点标题展开内容；↑较新/↓较旧按钮（无滚轮切换）"]
    JS --> DFMUI["dfmHTML(st.dfm)：通过/提醒/阻断徽标 + 逐项列表"]
    JS --> DL["downloadsHTML(downloads)：报告/原理图/制造包 zip/Gerber/BOM/坐标/PCB 板图/网表"]
    JS --> PCBU["startPcb(): POST /api/pcb {project, auto_footprint, footprint_map}<br/>→ pollPcb(job_id) → 显示 footprint/DRC/zip_url/png_url"]
    CSS["web/style.css：深色科技风 + DFM 卡片/历史折叠样式"] --> UI
```

- **上游**：用户浏览器；`web/server.py`（同目录 `server.py` 同时提供 API 与静态文件）。
- **下游**：`/api/bootstrap`、`/api/run`、`/api/approve`、`/api/pcb`、`/api/asset/*`、`/api/file`。
- **注意**：
  - 全局**没有滚轮切换版本**（用户明确要求删除，`onHistoryWheel` 已不存在）。
  - 轮询只读本地 state，不调 LLM；页面不自动发起运行。
  - 历史记录版本号 `vN` 按 `S.runs` 倒序计算（最新最大）；`refreshRuns` 合并后按 `run_id` 降序排序。

---

## M10 · 工具化/测试/回归/多模型

**职责**：把 Agent 能力暴露为 MCP 工具与脚本；提供测试与回归保障；提供多模型对比脚手架。

```mermaid
flowchart LR
    subgraph MCP["mcp_server.py（stdio JSON-RPC，16 工具）"]
        T1["sim_guide / list_cases / case_info / sim_run / sim_optimize / sim_montecarlo"]
        T2["sim_flow_list / sim_flow_run / sim_flow_status / sim_flow_resume"]
        T3["lceda_doctor / lceda_search / lceda_build / lceda_inspect"]
        T4["pcb_build / pcb_project"]
    end
    T1 & T2 & T3 & T4 -- "run_cli: python -m lceda_sim_agent ... --json" --> CLI["cli.py"]
    REG["scripts/regression.py<br/>6 条语料 → CLI agent run --auto-approve --json<br/>统计 done/迭代/PCB DRC/制造包/DFM/耗时<br/>--list/--only/--merge/--no-approve"] --> CLI
    MC["scripts/model_compare.py<br/>多 OpenAI 兼容模型 × 4 需求<br/>JSON/schema/一次性 ngspice 仿真/耗时/token"] --> DF["designflow._chat_json/_sanitize/synthetic_netlist + simrun"]
    SM["scripts/smoke_mcp.py"] --> MCP
    HTTP["scripts/mcp_http.py（Streamable HTTP 桥接 :8766）<br/>合并 mcp_server（16 立创工具）+ multism新工作室 mcp_server（27 KiCad/Studio 工具）= 43<br/>端点 /mcp、/mcp/lceda、/mcp/kicad；兼容 JSON 与 SSE-only Accept<br/>供豆包等非 stdio 客户端配置自定义连接器"] --> MCP
    TEST["tests/test_agent_flow.py / test_agent.py / test_pcb.py / test_w1.py ..."] --> Core["核心模块"]
```

- **MCP 工具清单（16）**：`sim_guide, list_cases, case_info, sim_run, sim_optimize, sim_montecarlo, sim_flow_list, sim_flow_run, sim_flow_status, sim_flow_resume, lceda_doctor, lceda_search, lceda_build, lceda_inspect, pcb_build, pcb_project`。
- **插件包**：`~/.workbuddy-ai/plugins/marketplaces/workbuddy-plugins-local/lceda-sim-agent/`，其中 `server/mcp_server.py` 必须与仓库根 `mcp_server.py` 保持一致（`tests/test_agent.py::test_plugin_bundle` 会断言）。
- **回归脚本**：`runs/regression/summary.{json,md}`；语料见 `CORPUS`（单电源反相放大、两级同相放大、反相一阶低通、TL072 同相放大、OP07 反相放大、Sallen-Key 二阶低通）。
- **注意**：改 `mcp_server.py` 后记得 `cp mcp_server.py` 到插件包并同步 VERSION；`config.models.json` 已 gitignore。
