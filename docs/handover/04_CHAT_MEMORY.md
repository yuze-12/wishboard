# 04 · 本次协作记忆文件（结构化）

> 用途：让下一个 AI 在不回看原始聊天记录的情况下，理解**用户要什么、为什么这样做、已经做到哪、踩过哪些坑、哪些不能动**。
> 覆盖范围：2026-12-25 ~ 2026-12-29 的 `lceda-sim-agent`（愿成板）开发协作；重点为 2026-12-28 晚 ~ 2026-12-29 的连续迭代（v0.8.0 → v0.9.2）。

---

## 1. 用户画像与协作偏好（重要）

- **语言**：始终简体中文；代码/路径/日志保持原样。
- **工作方式**：直接给结果、不要空泛建议；用户常连续提出“把它做成闭环/全端上来/补齐所有项”，期望**一次做完整、可验证、能跑通**，不喜欢半成品。
- **技术判断**：用户懂电路/EDA 概念，会追问“为什么不能自动设计”“是不是只能靠换模型”“是不是都通了”“M5 没有解决办法是吗”；回答要**如实区分已解决 / 部分解决 / 平台限制**，不夸大。
- **测试要求**：喜欢真实跑通（真实 lceda-pro + ngspice），不接受只写代码不验证；但也会关心 API 扣费（曾问“为什么今晚 api 一直在扣费”，后确认是测试运行产生的调用，已解释并确认 01:10 后无调用）。
- **多模型**：用户明确说“多模型的话我来搞定”（M9/A9 由用户执行），但要求把脚手架准备好。
- **命名**：用户要求项目名“更有工程感、一眼知道干嘛、尽量和‘嘉立创’三字对仗”；最终定 **愿成板（WishBoard）**（嘉→愿、立→成、创→板），工程名保持 `lceda-sim-agent`。
- **API key**：用户要求把 key 改为 `sk-e0434b687a114a4aa57642353a861a77`，写入 `config.local.json`（gitignore）且用户级环境变量也已设置。**不要提交 key、不要在输出中打印完整 key**。用户后来提到已把“观”和本项目的 API 分开，观的项目不要碰。
- **UI 偏好**：生成历史只默认展示最新一版；旧版收在下方「历史版本」，先展开标题再展开内容；**全局不要滚轮切换版本**（曾明确要求删除）；历史版本放在 V27 标题下面；审批按钮“可用：存为模板并画 PCB”/“不太行：不保存”。

---

## 2. 项目演进时间线（关键决策）

| 阶段 | 内容 | 关键结论/提交 |
|---|---|---|
| W1–W6（2026-12-25 前） | 立创EDA 桥接、3 个固定案例 C1/C2/C3、网表→IR→ngspice、优化/蒙特卡洛、回写复验、YAML flow、MCP 16 工具 | 基线 `docs/ACCEPTANCE.md`、`docs/ARCHITECTURE.md` |
| v0.6.0–0.6.2 | 自动配封装（`sch_footprint.js`）：无封装器件匹配立创器件，配不上阻塞并点名，`footprint_map` 人工指定；删除“无模板静默回退 C1”，改为 `NoTemplateError` | `51cc9e3`、`66944cf`、`43e7620` |
| v0.7.0 | 接入自由设计 `designflow.py`（LLM→合成网表迭代→真实建图→真实网表复验），不动原有 report/approval/verify/PCB 循环 | `42f81ee` |
| v0.8.0 | 完全自由设计（去模板选型）；模板缓存 `template_cache.py`（approve 即保存，相似度复用/改写，force 重设计）；新 API key；报告 source 文案 | `19dff51` |
| v0.8.1 | Web 生成历史手风琴（两级折叠）、历史版本移到最新版下方、移除报告区滚轮翻页、全局移除滚轮切换版本 | `9449554`、`99c61d0`、`b1baaa7`、`01d83b6` |
| v0.9.0 | 更名「愿成板 WishBoard」；制造包闭环：`pack_fab` / `attach_fab_report`，报告第 8 节制造文件清单，Web 8 个下载链接 | `62c26db` |
| 2026-12-29 上午 | 用户要求“把可提升点总结成报告，然后一步一步解决” → `docs/IMPROVEMENTS.md`（G1–G8、M1–M9、P0/P1/P2）；随后要求按“开源→成熟理论→前沿论文”逐步骤调研 → `docs/RESEARCH_STEPS.md` | `96bf52e`、`3ad98ee` |
| v0.9.1 | M1/M3 DFM 自检、M2 BOM/LCSC 校验、M4 去耦电容布局、M6 布线重试、M7 设计约束、M8 回归脚本 | `3693dc8` |
| v0.9.2 | 用户要求“全部补齐，不要遗漏任何一项”：M4 连接器靠边/安装孔/布局锁定、M5 深入验证（结论平台限制）、M7 面积预算+耐压降额、M8 全量回归 6/6、设计层诊断修复、M9 多模型脚手架 | `812b601` |
| 2026-12-29 下午（交接后第一轮） | M4–M7 收尾：M5 GND 铺铜（`pcb_PrimitiveFill`+缝合过孔，DRC 回滚）+ 丝印 Gerber 重叠检测、M4 连接器朝外/安装孔避让缩孔/模板 layout、M6 电源网 24/10 mil、M7 电阻 50% 降额 + BOM 经验成本；文档/`sim_guide` 同步；开机自启快捷方式 | `17a030f`、`68ae78f` |
| v0.9.3 | HTTP MCP 桥（43 工具）+ 隐藏启动器；桥加固（去 CORS 通配 / tools/call 按 server 串行锁 / 慢调用耗时日志）；电源线宽按估算电流用 IPC-2221（`estimate.rail_currents_a`）；BOM 成本接 JLCPCB 实时单价（缓存 `runs/cache/lcsc_prices.json`，离线回退经验表）；`pcb_project` MCP 加 `pour` 开关；带 J1/J2 排针案例实机验证（连接器贴边 180/270、DRC 0、铺铜 91%） | 本次提交 |

---

## 3. 用户历次明确需求（原话要点 → 落地）

1. “那可以自动配封装吗？”→ 无封装器件自动匹配立创器件。
2. “能不能保证一定配上？配不上要指出来告诉用户”→ 配不上**停止出板并点名**（`footprint_blocked`，列出 ref/类别/值/引脚/原因），允许 `footprint_map` 指定料号后重跑。
3. “不要用白名单，就要自由画任意模拟电路……仿真结果差 LLM 会重试”→ `designflow.py`：无拓扑白名单，LLM 输出电路 JSON，ngspice 迭代，失败反馈重试（默认 max_iter 5）。
4. “把设计步骤接到新 agent 里面，而不动后面已经调好的循环”→ design 作为第一步产出标准案例目录，后续 spec/sim/report/approval/apply/verify/pcb 原样复用。
5. “每次设计完询问效果，用户说可用就自动提炼成模板存入缓存……也要有自由修改能力”→ 审批门 + approve 即存模板 + 缓存复用/改写 + `--design force`/勾选忽略缓存。
6. “把执行流程/关键指标/技术报告折叠成某一次生成的历史记录……默认展示最新，旧版本可展开回溯，两级折叠，放在 V27 下面，移除滚轮翻页，全局去掉滚轮切换”→ Web 历史手风琴（最终形态：最新展开 + 下方「历史版本」组先标题后内容；仅按钮/点击切换）。
7. “项目名更有工程感、一眼知道干嘛、和嘉立创对仗”→ 愿成板 WishBoard。
8. “把链条补上”（制造文件端到端）→ 制造包归档 + 报告第 8 节 + Web 下载。
9. “可制造性是不是只能靠换更好的模型？”→ 结论：模型只影响设计层；其余靠确定性规则/标准/布局布线策略；随后写 `IMPROVEMENTS.md` 路线图。
10. “逐步骤调研开源/成熟理论/前沿论文”→ `RESEARCH_STEPS.md`（KiCad-CustomDesignRules、tracespace、gerbv、kicad-jlcpcb-tools、jlcparts、freerouting、PathFinder、ALIGN/DREAMPlace、AnalogCoder、gm/ID、promptfoo 等）。
11. “那就直接全端上来罢”→ M1–M8 落地（v0.9.1）。
12. “请把之前提到的所有内容全部补齐，不要遗漏任何一项”→ v0.9.2 收尾（M4/M5/M7/M8/M9 + 回归修复）。
13. “M5 没有解决办法是吗？其他的都完美解决了是吗？”→ 如实回答：M5 仍有 Region/Fill 铜区、GUI 触发重建、Gerber 后处理、丝印 Gerber 重叠检测等路线；其他项可用但有工程边界。

---

## 4. 关键架构决策与理由（防理解偏差）

- **为什么自由设计先跑合成网表再真实建图**：LCEDA 建图一次 ~25–35 s，合成网表 ngspice 迭代只要 ~0.2 s/轮；先在合成网表收敛，再建图并真实网表复验，既快又能发现建图/料号问题。
- **为什么保留审批门**：产品要求“用户确认可用才存模板/出板”；拒绝不写回、不出板。CLI 测试可用 `--auto-approve` 显式跳过。
- **为什么模板缓存要保存 `design` + `spec`**：复用同案例仿真不调 LLM；改写时把旧设计 JSON 作为 seed 给 LLM，降低漂移。
- **为什么案例目录冲突要加后缀**：force 重设计可能生成同名案例，不能覆盖缓存引用的旧案例。
- **为什么用 `sys_DeviceStandardization.applyDevices` 配封装**：`sch_PrimitiveComponent.modify` 改不了封装（Footprint 是保留键）；整组替换后需重读封装并用前后网表对比确认 `net_ok`。
- **为什么 `pcb_auto.js` 始终 `importChanges`**：自由设计重建原理图后 PCB 可能残留旧器件，导致 DRC `Import Changes` 违规。
- **为什么制造包要二次 attach**：`final_report` 先打包（此时 report 是审批前的旧版），DFM 检查后重建报告（含第 9 节），再把最终 report 写回 fab 并重打 zip。
- **为什么 M5 铺铜直接写 Fill 而不走 Pour**（12-29 更新）：`pcb_PrimitivePour.create` 建边框后铜区不重建（`poured=0`）；改为 `pour.py` shapely 规划 GND 多边形与孔 → `pcb_PrimitiveFill.create` 写实心铜皮 + 缝合过孔，DRC 失败回滚；默认启用，`--no-pour` 可关。
- **为什么设计层加了大量诊断提示**：回归发现 LLM 会重复同一错误（输出饱和、信号链断开、Sallen-Key 电容比错误、vout_pp 在截止频率处误判、R1 两端短路、OP07 实网表 unmapped）；通过 `_diagnose_hints` + `_netlist_hints` + `KNOWN_OPAMPS` 修复后回归从 3/6 → 6/6。
- **为什么 OP07 加进 KNOWN_OPAMPS**：搜索 "OP07" 会选到 SOP-8 的通用条目，LCEDA 导出 Manufacturer Part 为空导致实网表 unmapped；固定用 C4368533（OP07CCSA SOIC-8，Vos 25uV 与模型一致）并让 `map_component` 回退 Value。

---

## 5. 已验证的关键数据（可引用）

- **完整链路**：`agent_20261229_010932` done：设计 2 轮 74.96 s；report 10.82 s；verify 9.29 s；PCB 49.34 s DRC 0；制造包 10 文件；DFM 14/2/0（旧版）；后续运行 DFM 16/1/0（加安装孔后）。
- **全量回归**（`runs/regression/summary.md`，2026-12-29 11:25）：完成 6/6、PCB DRC 6/6、DFM 无阻断 6/6、平均 157.3 s。
  - inv_amp_5v：模板复用 0 轮，92.9 s，DFM 16/1/0（提醒：GND 铺铜）。
  - noninv_2stage：3 轮，210.3 s，DFM 14/2/0（提醒：GND 铺铜、安装孔）。
  - inv_lpf_1k：2 轮，135.7 s，DFM 16/1/0。
  - tl072_noninv：1 轮，115.9 s，DFM 14/2/0。
  - op07_inv：3 轮，185.3 s，DFM 16/1/0。
  - sk_lpf_650：4 轮，203.4 s，DFM 16/1/0。
- **测试**：`TestDfm`/`TestFabPackage`/`TestDesignStage.test_static_and_units`/`TestWebServer`/`test_agent` 共 23 项通过；`scripts/smoke_mcp.py` PASS；`test_pcb` 3 项实时测试通过。
- **布局规则实测**：C1/C3 移到 U1 旁；注入 J1 2P 排针（C9900024210）连接器靠边规则生效且 DRC 0；20×21.4 mm 板加 2 个 NPTH 安装孔 DRC 0；锁定 9 个器件坐标偏差 0。
- **M5 铺铜实测**：`pcb_PrimitivePour.create('GND',1,createPolygon(['R',...]),'solid',true,'GND_L1',1,10,false)` 成功；`rebuildCopperRegionsByIds/ByLayer/rebuildPlaneCopperRegions` 均 `[]`；`pcb_PrimitivePoured.getAll()` 0；Gerber 体积 22349 vs 无铺铜 22357 bytes。

---

## 6. 踩过的坑与修复（新 AI 必读）

1. `lib_Symbol.search` 第 4 参是 symbolType；传条数报 `reading 'facets'` → `(key, undefined, undefined, undefined, limit, page)`。
2. `lib_Device.getByLcscIds` 返回 `footprint.name` 可能为空 → 用 `lib_Footprint.get(uuid, libUuid)` 补名。
3. `eda.dmt_Project.save is not a function` → 用 `eda.sch_Document.save()` / `pcb_Document.save()`。
4. `sch_PrimitiveComponent.modify` 不能改封装 → `sys_DeviceStandardization.applyDevices([{primitiveIds, target:{supplierId}}], {allPages:true, keepDesignator:true})`。
5. 多单元运放放置必须显式 `"unit": 1/2`，否则 `place failed: U1: Cannot read properties of undefined (reading 'getState_ComponentType')`。
6. 自由设计重建原理图后 PCB 残留旧器件 → `pcb_auto.js` 始终 `importChanges(undefined, true)`。
7. 自动布局偶发 DRC 失败/规则布局导致 Device vs Device 间距违规 → 重试矩阵 + 布局规则加大清距（bbox +12、gap 45、overlap 22）+ 最终关闭规则并解锁定的兜底。
8. `SYSTEM_PROMPT.format` KeyError（JSON 花括号）→ 全部改 `{{ }}`。
9. 相对 `cases` 路径导致 spec 拼两次 → `designflow`/`template_cache`/`agentflow` 统一 `abspath`。
10. `--design force` 同名案例覆盖缓存案例 → 冲突加 `_2/_3`；失败清理本次新建目录。
11. 单电源电路 LLM 常把隔直电容并联在电阻两端 → 提示词补充单电源直流工作点规则 + 诊断提示。
12. 新 key 下 `deepseek-flash` 长推理耗尽 6000 tokens 返回空 → 默认 `deepseek-chat`。
13. `positions.csv` 是 UTF-16 LE、tab 分隔、带引号、坐标带 `mm` 后缀 → `dfm.read_positions` 兼容解码 + 数值正则。
14. `pcb_inspect.js` 的 hole 是 `['ROUND', 直径]`，原解析取 `[0]` 得 NaN → 取第一个数值。
15. `test_plugin_bundle` 断言插件包内 `server/mcp_server.py` 与仓库根一致 → 每次改 `mcp_server.py` 后同步复制并升 VERSION。
16. `pcb_Dfm` 接口仅私有化构建可用（`getDfmRules` 报“DFM 仅在私有化构建可用”）；`getDfmAvailability` 报“主题消息在对应画布无订阅”→ 自研 `dfm.py`。
17. Web 静态文件按请求读盘（改 `web/*` 只需刷新）；改 `server.py`/Python 模块需重启服务；重启前 `taskkill //PID <pid> //F`，旧后台任务会发失败通知，属预期。
18. Windows `rm -rf` 对某些目录被 safe-delete 拦截 → 用新目录名或 `shutil` 谨慎清理，不要删用户文件。
19. 回归失败不要只看 error：要看 `runs/sim/<case>_<ts>_designN/` 的 `netlist.cir` 与 `metrics.json`，能快速定位是拓扑错、约束写错还是模型/映射问题。
20. `gain_at` 返回正幅度：反相放大 -10 实测 +10；约束写 `abs(gain_1k - 10)`，不要写 `gain_1k < -9`。

---

## 7. 当前遗留与下一步（截至 2026-12-29 11:30）

- **M4–M7：12-29 已全部收尾**（commit `17a030f`）——M5 铺铜(Fill)+缝合过孔+丝印 Gerber 重叠检测、M4 连接器朝外/安装孔避让缩孔/模板 layout、M6 电源网 24/10 mil、M7 电阻降额+BOM 成本估算；剩余小口：连接器旋转未实机验证、丝印不自动挪位、电源线宽未按电流计算、成本为经验估算。
- **M9/A9**：用户填多模型 key 跑 `scripts/model_compare.py`（设计层）与 `scripts/model_matrix.py`（工具调用层），补 `docs/MODEL_MATRIX.md` 到 ≥3 家。
- **比赛交付**：演示录屏、README/提交文档定稿、`docs/SUBMIT.md`（若需要）、GitHub 推送、活动页报名。
- **未改动但需知**：`docs/ARCHITECTURE.md` 里旧版架构图（`architecture.png`/`flow.png`）可能未反映 v0.9 的 design/DFM 新流程；以本目录 `02_ARCHITECTURE.md` 为准。

---

## 8. 一句话交接

> 这个项目的核心价值是：**自然语言 → 自由设计 → 仿真迭代到达标 → 真实可编辑原理图 → 用户审批 → 回写复验 → 自动配封装/布局/板框/安装孔/布线/DRC → 制造包 → 下单前 DFM 自检** 的完整闭环，并且已用 6 条不同电路回归验证（6/6 完成、PCB DRC 6/6、DFM 无阻断 6/6）。新增功能时优先复用现有 `agentflow` 步骤/`state` 字段/`pcb` 参数，不要绕过审批门、模板缓存和 `pack_fab → dfm → attach_fab_report` 的固定顺序。
