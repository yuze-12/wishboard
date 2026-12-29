# 05 · 新 AI 上手与防误解开发指南

> 目标：让新接手者在不破坏现有闭环的前提下安全扩展。先读 [`02_ARCHITECTURE.md`](02_ARCHITECTURE.md) 与 [`03_MODULES.md`](03_MODULES.md)，再按本文件操作。

---

## 1. 环境与启动

| 项 | 值 |
|---|---|
| Python | `E:/python/python.exe`（3.x；运行需 `PYTHONPATH=src`） |
| 立创EDA 专业版 | `E:/LCEDA-Pro/lceda-pro.exe`（4.1.140；支持 `open --headless` / `invoke --code-file`） |
| ngspice | 路径在 `config.local.json` 的 `ngspice` 字段 |
| LLM | `config.local.json` 的 `llm: {provider, api_key, model}`（默认 `deepseek-chat`）；`reqspec.available_provider()` 优先读它，其次环境变量 |
| 工作目录 | `C:/Users/yuze/WorkBuddy AI/2026-12-19-22-33-02/lceda-sim-agent` |
| Web | `E:/python/python.exe web/server.py --port 8765` → `http://127.0.0.1:8765/` |

**启动/重启 Web**：改 `web/index.html|app.js|style.css` 只需刷新（服务端按请求读盘）；改 `web/server.py` 或任何 `src/` 模块需重启进程（先 `netstat -ano | grep 8765` 找 PID → `taskkill //PID <pid> //F` → 重启）。旧后台任务失败通知属预期。**长期常驻**用 `web/start_services_silent.vbs`（静默启动 8766 MCP 桥接 + 8765 Web，独立于 WorkBuddy 会话；可放 `shell:startup` 开机自启）——WorkBuddy 的后台任务在会话/应用重启后可能被清理，豆包会报 `10061` 拒绝连接。

**常用命令**：

```bash
PYTHONPATH=src E:/python/python.exe -m lceda_sim_agent doctor
PYTHONPATH=src E:/python/python.exe -m lceda_sim_agent agent run "<需求>" [--design auto|force|off] [--auto-approve] [--json]
PYTHONPATH=src E:/python/python.exe -m lceda_sim_agent agent resume <run_id> [--reject] [--json]
PYTHONPATH=src E:/python/python.exe -m lceda_sim_agent pcb-project "<工程路径或工程名>" [--no-auto-footprint] [--footprint-map R7=C25804] [--no-layout-rules] [--no-mounting-holes] [--mounting-hole-mm 3.0] [--mounting-inset-mm 2.5] [--json]
PYTHONPATH=src E:/python/python.exe -m lceda_sim_agent pcb <case_id>
PYTHONPATH=src E:/python/python.exe -m lceda_sim_agent sim <case_id>
PYTHONPATH=src E:/python/python.exe scripts/regression.py --list | --only 0,2 | --merge
PYTHONPATH=src E:/python/python.exe scripts/model_compare.py --config config.models.example.json --dry-run
PYTHONPATH=src E:/python/python.exe scripts/smoke_mcp.py
E:/python/python.exe scripts/mcp_http.py --port 8766   # HTTP MCP 桥接（豆包等）：/mcp 合并 43 工具（16 立创 + 27 KiCad/工作室），/mcp/lceda 或 /mcp/kicad 单独暴露；/health 检查
```

---

## 2. 测试矩阵

| 命令 | 覆盖 | 耗时 | 依赖 |
|---|---|---|---|
| `unittest tests.test_agent_flow.TestDfm tests.test_agent_flow.TestFabPackage tests.test_agent_flow.TestDesignStage.test_static_and_units tests.test_agent_flow.TestWebServer tests.test_agent tests.test_pcb.TestPcbAutoFootprint.test_js_and_cli` | DFM/制造包/静态前端/设计 schema 提示/预算降额/回归脚本 dry-run/MCP 静态/CLI 帮助 | ~3 s | 无 |
| `scripts/smoke_mcp.py` | MCP 16 工具与 c1 案例 | ~10 s | ngspice（可选） |
| `tests.test_pcb.TestPcbGeneric.test_live_generic_project` | 通用 PCB 实时：自动布局+规则布局+安装孔+布线+DRC+导出+inspect | ~45 s | lceda-pro |
| `tests.test_pcb.TestPcbAutoFootprint` | 自动配封装/阻塞/`footprint_map` | ~2.5 min | lceda-pro |
| `tests.test_agent_flow.TestDesignStage.test_live_design_case` | 自由设计实时（LLM+LCEDA） | 1–3 min | LLM + lceda-pro |
| `scripts/regression.py` | 6 条需求全链路回归 | ~10–15 min | LLM + lceda-pro + ngspice |

**建议**：改 Python 逻辑先跑第一行；改 JS 注入先 `node -e "new Function('eda','__CLI__','return (async()=>{'+code+'})')"` 校验语法，再跑 `pcb-project` 或对应 live 测试；改 LLM 提示/诊断跑 `--only <失败用例>` 回归，别直接全量。

---

## 3. 数据契约（别改坏）

- `case.json`：`{id,title,friendly,name,description,parts:[{ref,lcsc,unit,x,y?}],nets:{ref:{pin:net}},targets,cautions,notes,board?{width_mm,height_mm,positions_mil,rules,skip_nets}}`。自由设计案例 `parts` 由 `_expand_placements` 生成（双运放 unit 1/2）。
- `spec.json`：`{case,analyses:["ac","tran"],measures:{name:{analysis,vector,fn,...}},constraints:[expr],sources:[{ref,pos,neg,spec}],device_models?,ac_cmd?,tran_cmd?}`。
- `state.json`：见 `02_ARCHITECTURE.md` 第 2 节；新增字段记得加入 `agentflow._public` 白名单才会到 Web/CLI/MCP。
- `pcb.json`（run 与 out_dir）：`{passed,drc_passed,drc_total,board,components,autoroute,route_ms,writeback,files,fab_zip,fab_dir,board_png,error,inspect?,attempts?,layout_rules?,mounting_holes?,footprint?,generic?}`。
- `fab_manifest.json`：`{case,generated,files:[{rel,label,bytes}]}`；`fab/` 目录为归档真源，zip 由 `_write_fab_zip` 重打。
- `dfm_report.json`：`{case,generated,rules,summary:{pass,warn,fail,info,blocked},checks:[{id,label,status,detail,category}]}`。
- `designs_cache/<tpl_id>.json`：`{id,requirement,title,keywords,numbers,design,spec,case,uses,created/updated}`。
- `layout.json`：`{case,board,positions:{ref:{x,y,rotation,layer}}}`（mil 坐标）。

---

## 4. 常见扩展点（怎么改）

### 4.1 新增 DFM 检查项
1. 在 `dfm.py::evaluate` 里 `add("my_check", "检查项名", "pass|warn|fail|info", "说明", "类别")`。
2. 需要 PCB 几何 → 在 `js/pcb_inspect.js` 增加字段（保持只读）；需要文件 → 在 `evaluate` 里解析 `fab_dir`。
3. 如需新文件进制造包 → 在 `pcb._FAB_LABELS` 加标签（`attach_fab_report` 会自动收录 `fab/` 新文件）。
4. 单测加在 `tests/test_agent_flow.py::TestDfm`（用 `_fixture` 构造临时 fab + inspect）。

### 4.2 新增器件/模型支持
- 运放：`designflow.KNOWN_OPAMPS` 加 `{lcsc,mpn,footprint,kind}`；`models.OPAMP_*` 与 `models/*.lib` 加子电路；`designflow.SYSTEM_PROMPT` 写清引脚。
- 其它器件：优先让 LLM 用 `kind=custom` + 顶层 `models` 内联 `.subckt`；若要长期支持，在 `models.map_component` 加映射并补模型文件。
- 自动配封装：在 `js/sch_footprint.js` 的 `categoryOf / CAT_WORD / buildQueries / pkgMatch / catMatch / scoreCandidate` 扩展位号类别与匹配规则。

### 4.3 调整设计层提示/诊断
- 提示词：`designflow.SYSTEM_PROMPT`（**注意 JSON 示例里的花括号要写 `{{ }}`**，因为 `.format(example=...)`）。
- 数值诊断：`designflow._diagnose_hints(metrics, constraints)`。
- 拓扑诊断：`designflow._netlist_hints(obj)`（短路/悬空/无负反馈/级间未连）。
- 回归验证：`python scripts/regression.py --only <idx> --merge`。

### 4.4 调整布局/布线规则
- 布局规则在 `js/pcb_auto.js` 的 `layout_rules` 块（caps/connectors/locked）；改动后跑 `test_live_generic_project` 与一条真实 `agent run`，确认 DRC 0。
- 布线重试在 `pcb.pcb_from_project` 的 `plan`（spread/layout_rules/locked 组合）；规则参数通过 `route_rules` 传入 `pcb_route.js`。
- 安装孔在 `js/pcb_mounting_holes.js`（参数 `hole_mm/inset_mm/clearance_mm/max_holes`，失败自动回滚）。

### 4.5 Web UI
- 结构：`web/index.html`（单列：01 需求 / H 生成历史 / P 任意工程出 PCB）；逻辑在 `web/app.js`（`S` 状态、`renderHistory`、`renderBody`、`dfmHTML`、`downloadsHTML`、`pollRun`、`startRun`、`approve`、`startPcb`）；样式 `web/style.css`。
- 新数据字段：先在 `agentflow._public` 加 key，再在 `app.js` 渲染。**不要恢复滚轮切换版本**。

### 4.6 新 MCP 工具
- `mcp_server.py` 的 `TOOLS` + `call_tool` 加分支（一般 `run_cli([... "--json"])`）；`VERSION` 升版本；复制到插件包 `~/.workbuddy-ai/plugins/marketplaces/workbuddy-plugins-local/lceda-sim-agent/server/mcp_server.py`；跑 `scripts/smoke_mcp.py` 与 `tests.test_agent`。

---

## 5. 红线（不要做）

1. **不要绕过审批门**：`waiting_approval` 必须由用户确认（或显式 `--auto-approve`）；拒绝不能写回/出板。
2. **不要改变 `final_report` 的顺序**：`pack_fab` → `dfm.run_checks` → `_build_report` → `attach_fab_report`（否则报告第 9 节/制造包不一致）。
3. **不要删除/破坏模板缓存语义**：approve 保存、同目标复用、数字变化改写、force 重设计、案例冲突加后缀。
4. **不要提交密钥**：`config.local.json`、`config.models.json` 均 gitignore；`config.models.example.json` 只放占位。
5. **不要未经确认自动铺铜**：当前平台 headless 铺铜不生成铜区，开了会出“只有边框”的 Gerber；除非你验证 `poured>0` 且 Gerber 体积/内容变化。
6. **不要并发操作同一个 lceda 工程**；每次会话结束 `close(sid, destroy=True)`；发现 `lceda-pro.exe` 孤儿占用工程时先清理。
7. **不要改工程名/MCP `serverInfo.name`/插件包名**（`lceda-sim-agent`），外部依赖它们；显示品牌名是「愿成板 WishBoard」。
8. **不要恢复已删除的 UI 行为**：滚轮切换版本、报告区滚轮翻页、旧版默认全展开。
9. **不要删除历史 run 目录/制造包**（用户重视回溯）；测试产物不要提交 `cases/c1.../fab` 变更（提交前 `git checkout -- cases/...` 还原）。
10. **不要把 `runs/`、`designs_cache/`、`cases/auto_*/` 提交进 git**（已 gitignore；若新增目录记得忽略）。

---

## 6. 提交与文档习惯

- 每次改动：更新 `docs/PROGRESS.md`（追加小节）、必要时 `docs/IMPROVEMENTS.md` 状态表；提交信息写清范围（如 `Manufacturability M4/M5/...; v0.9.2`）。
- 版本号：`src/lceda_sim_agent/__init__.py` 与 `mcp_server.py::VERSION` 同步（当前 0.9.3）。
- 新增测试：放 `tests/test_agent_flow.py`（无 LCEDA）或 `tests/test_pcb.py`（实时）；测试名要能看出验证点。
- 文档索引：`README.md` 已链接 `docs/PROGRESS.md`、`IMPROVEMENTS.md`、`RESEARCH_STEPS.md`、`docs/handover/README.md`（提交交接材料时记得把 handover 链接补到 README）。

---

## 7. 排障速查

| 现象 | 先查 |
|---|---|
| `place failed: U1: Cannot read properties of undefined (reading 'getState_ComponentType')` | 多单元运放是否显式 `unit`；`_expand_placements` 是否被绕过 |
| `unmapped components: U1`（实网表） | LCEDA 导出的 Manufacturer Part 是否为空 → `models.map_component` 已回退 Value；`KNOWN_OPAMPS` 是否有该器件 |
| 设计反复失败且指标完全一样 | 看 `runs/sim/<case>_*_designN/netlist.cir`；`_diagnose_hints/_netlist_hints` 是否覆盖该错因；反馈消息是否真的包含提示 |
| PCB DRC 失败（Device vs Device） | 布局规则间距/IC bbox 是否够大；重试矩阵是否触发；`stages.attempts` 与 `drc_violations` |
| 自动配封装阻塞 | `footprint.unresolved` 的 ref/类别/值/引脚/原因；用 `--footprint-map` 指定料号 |
| Web 页面没更新 | 静态文件刷新即可；若字段没出现，检查 `_public` 白名单与是否重启 `server.py` |
| 制造包缺文件/报告第 9 节缺失 | 是否走了 `pack_fab → dfm → _build_report → attach_fab_report`；`fab/` 是否被清空 |
| 测试改脏了仓库 | `git checkout -- cases/c1_ne5532_amp` 并删除新增的临时 fab zip |
| lceda 调用超时/卡住 | 检查残留 `lceda-pro.exe`；关闭旧会话；`runs/agent/<id>/state.json` 里 `steps` 卡在 running 的 run 可用 `agent resume <id>` 恢复 |
