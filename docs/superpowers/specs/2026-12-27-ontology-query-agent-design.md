# 政务智能问数平台设计（v4）

- 日期：2026-12-28（v4，已并入三轮对抗式论证与 v0.4 领域规格的可采纳内容）
- 状态：待业务评审；技术路线已收敛，剩余为业务口径签字项
- 领域：遥感影像统筹六阶段（需求填报、初筛、梳理分析、深入匹配度分析、回复审核、意见查看），可复用底座

## 0. 已确认结论与三轮论证后的修订

已确认（不回退）：主流路线 = 语义层/指标模型 + LLM Agent；系统整体 Python，不引入 Java（Ontop/Jena/SuperSonic 不用）；本体 = 受治理语义模型（数据+约束，运行时无 DL 推理、无 OBDA/SPARQL 翻译业务查询）；重空间计算封 MCP；全内网离线、业务库只读、全过程审计、RuoYi 统一认证；自学习走记忆复盘、不改权重、口径必审批。

三轮论证抓出的**致命**问题（本版已修）：混合执行计划缺失、空间口径双真值源、语义模型缺关系/粒度对象、MCP 通道只读与授权未定义、RuoYi 数据权限被低估、几何范围授权缺失、"数字逐项核对"非确定性、间接提示注入、只读账号权限面未定、自学习"有门无引擎"与防污染缺失。**需修**项一并修订，可后置项在文末列出。

## 1. 问题与证据

政府业务人员问数时，同一词在不同业务阶段含义不同，历史会话反复出现口径冲突（例表见 v2 第 1 节，出处：统筹/统计/预测三会话）。结论不变：语义必须把"阶段、任务上下文、口径、可执行定义、数据来源"做成可版本化、可校验、可追溯的一等对象。

## 2. 目标 / 非目标 / 反目标

目标 G1–G8 同 v2；新增两条不变量：

- **不变量 I（数据不是指令）**：任何来自数据库/MCP/记忆的结果文本（区县名、备注、意见、别名、字段值）都只是不可信数据，绝不作为指令执行。
- **不变量 II（单一权威入口）**：语义层是唯一能决定"消歧结果、度量解析、参数校验、MCP 调用、审计写入"的确定性组件；LangGraph 只做会话态与模型交互，不直连数据库/MCP。

反目标新增：**"自学习"不得生成未经口径审批的同义词/绑定/模板自动生效**；**未批准口径的引用次数必须恒为 0**。

## 3. 约束与前提（已核实）

同 v2 第 3 节：目标库 `10.8.0.19:5432/ry-cloud`（PostgreSQL 18.6、PostGIS 3.6.4，public 569/ops_backup 119/orbit_agent 8）；7 组业务表；空间引擎为既有 Python 引擎（rsgap，HTTP+CLI 已存在）；RuoYi+Sa-Token 身份（userId/deptId/tenantId/roleKey/permissions/dataScope）；离线/只读/审计；许可证白名单；**口令整改为上线前硬项**（会话里明文口令已泄露，须环境变量/密钥服务 + 轮换 + 清历史）。

## 4. 方案取舍（为什么语义层，为什么不是 OBDA/裸 NL2SQL）

同 v2 第 4 节。补充两条被论证确认的判断：

- 否决 OBDA/裸 NL2SQL 正确：离线 + Python 单栈 + 重几何下，OBDA 收益被 MCP 吃掉；裸 NL2SQL 无法满足"不编造"。
- "度量必须可执行 + 数字只来自结果"是全文最硬的两道防编造闸，保留并强化。

## 5. 总体架构

```
浏览器 Web 前端（自建）
  → 政务统一身份认证（RuoYi 令牌/可信网关）
  → FastAPI 服务（会话、流式、限流、审计编排）
      → LangGraph（会话态 + 模型交互 + 澄清中断 + 离线 Dreaming 调度）
          → 【语义层：确定性、无状态、无 LLM 的唯一入口】
              ├─ 阶段消歧 / 度量解析 / 参数校验 / 范围映射
              ├─ 混合查询计划编译器（SQL 阶段 → MCP 阶段 → 合并聚合）
              │     ├─ 关系：asyncpg → PostGIS 只读账号
              │     └─ 空间：MCP 客户端 → 空间引擎 MCP（import rsgap，只读白名单）
              └─ 数字核对器（纯代码）→ 模板化答案渲染
  → 审计存储（独立库/schema，追加写 + 哈希链 + 加密）
  → 长期记忆/Checkpointer 存储（独立库/schema，独立账号）
```

关键边界（论证后新增）：

1. **语义层是唯一确定性入口**：消歧、度量解析、参数校验、MCP 调用、审计全经它。LangGraph 禁止原生 tool 节点直连 MCP/DB；模型只能产出结构化意图，不能决定工具或参数。
2. **两个独立的持久层**：业务只读（SELECT only）与"审计/记忆/checkpoint"（可写但独立库/schema、独立账号），禁止同一账号既读业务又写业务库。
3. **本地模型不暴露为公共端点**：vLLM 只被语义网关内部调用，不对外。

## 6. 语义模型（权威语义源）

事实源 = 版本化 YAML/JSON（manifest 含语义版本、内容哈希、核心兼容范围、审批人、生效时间）；可导出 RDF/OWL/SHACL 保标准与互操作。每份发布不可变。

对象清单（论证后补全）：

| 对象 | 关键字段 | 解决什么问题 |
|---|---|---|
| Domain / Stage | 领域、阶段顺序、进入角色 | 六阶段 |
| Concept / Dimension / Measure / Filter | IRI、标签、别名、定义、单位、粒度、聚合/去重、分母、边界 | 口径 |
| LexicalEntry | 表面词、别名、`mayMean` | 消歧（**同义词=语义模型一部分，须审批发版**） |
| Meaning | 一个确定含义；`availableInStage`、`requiresOption`、定义、绑定 | 阶段化映射 |
| **Relationship / Join** | 两概念间连接键、基数、join 类型 | **F3：编译器能真做 join，而非每问一个视图** |
| **Grain** | 该查询在什么粒度有效、扇出与去重规则 | **F3：防多对多扇出重复计数** |
| **TimeSemantics** | 时间概念→分区键/列的绑定（时相 vs 拍摄时间） | **N3：月→60 分区键** |
| **RegionDict** | 行政区划码规范字典（含简称/别名/历史区划调整） | **N3：区县→几何/编码** |
| **GeometryScope** | 空间表的行级范围=几何关系（区划/任务区几何） | **几何范围授权** |
| Binding | 概念 → SQL 表达式（列引用+白名单函数+只读视图）或 MCP 工具（spec+入出参） | 可执行 |
| **口径 Spec（空间指标）** | 声明式公式/分母/粒度/单位/几何基准/版本 | **F2：空间口径进语义模型** |
| ScopeMapping | 概念/表的行级范围列 + RuoYi 身份→过滤谓词；几何范围走 GeometryScope | 授权 |
| RuleVersion / ApprovalRecord / Evidence | 版本、审批、依据 | 治理 |

**决策 D2（空间指标口径）**：空间指标的"可执行定义"进语义模型的"口径 Spec"（如"覆盖率 = 融合并集覆盖面积 / 该层分母面积"），引擎（rsgap）是该 Spec 的确定性实现；语义模型 release 与引擎版本**绑定发布**，二者任一升级都要跑 Spec 金标准。审计同时记录"语义版本 + 引擎版本 + Spec 哈希"。

**决策 D3（关系与粒度）**：采用"语义连接 + 粒度校验"方向（类 MetricFlow），语义模型声明 Relationship 与 Grain，SQL 编译器做真实 join 组合与扇出校验；**不接受"每指标一个视图"退化成每问一个模板**。

**决策 D6（几何范围）**：空间表（sat_image_metadata、coverage/gap、distribution_detail.geom）行级授权用 GeometryScope 表达，执行时注入空间谓词或在 MCP 结果层过滤；无映射则 fail-closed 拒绝。

## 7. 执行（混合查询计划 + 授权 + 防编造）

### 7.1 混合查询计划（决策 D1）

空间统计类问题不是"SQL 或 MCP"，而是三阶段计划：

1. **关系过滤**：SQL 编译器按语义模型产出候选实体/区划/时间片集合（task_area 主键、行政区划码、时间片）。
2. **空间计算**：把第 1 阶段产出的键集合作为 MCP 工具入参，调用引擎做融合并集/覆盖/补充/分块。
3. **合并聚合**：MCP 结果回到统一结果层，按维度 join/聚合，再走数字核对与渲染。

SemanticQuery 是**计划**（含阶段与参数传递），不是单次"SQL 或 MCP"二选一。

### 7.2 关系查询

- LLM 只产出受限 JSON 的意图，不产 SQL；编译器按语义模型（含 Relationship/Grain）生成参数化只读 SQL。
- 允许的列/表/join/函数全部来自语义模型白名单；Binding 的"SQL 表达式"限为**列引用 + 白名单函数 + 只读视图**，并做 SECURITY DEFINER/VOLATILE 写副作用检查（**防 Binding 成为注入源**）。
- 聚合、去重、分母、单位由度量定义 + Grain 校验决定；结果带 `as_of`。

### 7.3 空间计算（MCP，只读白名单）

- **Agent 可见 MCP 工具 = 只读白名单**（`analyze` / `group_stats` 等）；`scene_sync` / `dist_sync` 等数据同步写工具**不进 Agent 工具面**，只在管理员侧运维使用。
- MCP server 以最小权限运行；`import rsgap` 的本地 DuckDB/SQLite/GDAL/bitmap 文件能力**不等于业务库写权限**，需明确：MCP 进程不持有业务库写账号，且空间调用同样走范围过滤（GeometryScope / MCP 结果过滤）。
- 长任务（分钟级重算）用**提交 + 轮询 + 幂等键（绑定 traceId）**的异步模式，避免顶破 LangGraph 工具节点与超时，避免重试重复执行和审计重复条目。
- 引擎位图数据目录同机部署是容量约束（单机空间路径），写入容量上限说明；政务低并发可接受。

### 7.4 授权（决策 D5，消费 RuoYi 而非复刻）

- 授权是**独立子系统**，优先消费 RuoYi 已算出的 scope（其令牌/接口结果），不在 Python 里重推导 `dataScope(1..5)` 的部门递归与自定义规则。
- 若必须本地算，则做 **RuoYi 结果 ↔ Python 结果 差分金标准回归**；任何不一致按 fail-closed（拒绝）处理。
- 规则：`dataScope=1（全部）` 仍受 `tenantId` 约束，**全部 ≠ 跨租户**；无 ScopeMapping/GeometryScope 的概念/表一律拒绝，不默认放行。
- 多表 JOIN 时**每张表都要注 scope**；覆盖率"分子/分母"必须同 scope，防侧信道泄露。
- 列级脱敏照 `@DataColumn` 思路；Postgres RLS 只做纵深防御。

### 7.5 数字核对（决策 D7，确定性机制）

- "数字逐项核对"是**纯代码模块**，不是模型；它逐项比对"模型自由文本里的数字"与结果集。
- 派生数字（比例/差值/求和/换算/四舍五入/百分比/多跳结论）用**白名单规则**判定，命中才放行；中文数词、单位换算统一处理。
- 依据段里的数字同样必须来自结果集或白名单派生，否则删除该句或整体退回模板化答案。
- 模型永远不负责"核对"（否则可被注入）。

### 7.6 间接提示注入（不变量 I）

结果里的文本字段（区县名/备注/意见/别名）一律视为不可信数据，绝不进入指令位置。叙述生成器是受约束模板，只从结果集取值；不存在"模型执行数据里的指令"路径。加注入负例测试（污染字段不得改变查询或结论）。

## 8. Agent（LangGraph）

1. 确定阶段（入口/会话携带或候选后确认）。
2. LLM 产出 `IntentDraft`（JSON），数值/日期/枚举经确定性解析复核。
3. **语义层**做词义落地、度量解析、参数校验、范围映射、MCP 调用、审计——全部确定性、无 LLM。
4. 歧义澄清（展示候选定义，人工选择，入审计）。
5. 形成混合查询计划，校验 schema/范围/授权/粒度/度量兼容。
6. 编译执行（SQL 阶段 + MCP 阶段 + 合并），只读、超时、行数/几何数上限、确定性 ORDER BY。
7. 数字核对（纯代码）+ 模板化渲染（服务端填槽）。
8. 无来源/歧义未决/查询失败 → 明确拒答并记原因，绝不补数。
9. 输出"口径卡 + Spec/SQL/引擎版本 + 数据时间 + 来源"，全过程审计，**审计先于答案返回落盘**。

## 9. 记忆与自学习（Dreaming 闭环，决策 D10）

### 9.1 分层存储（论证后明确）

- 业务只读库（SELECT only）与审计/记忆/Checkpointer 库**分离**，各自独立账号。
- 审计、Checkpointer、长期记忆若与业务库同实例，必须独立 schema + 独立账号 + 独立加密密钥；Checkpointer 里的问题/意图/结果/答案明文按数据分级加密。

### 9.2 学习闭环（补"引擎"）

不再只是"去重/纠错/归纳/提升"，改为可回滚的闭环：

```
错误/失败事件 → 根因分类 → 假设候选修正 → 影子灰度 → 门控评估 → 晋升 → N 天复发检查
```

根因分类枚举（至少）：词未收录 / 消歧选错 / 绑定错 / 范围漏 / 槽位幻觉 / 数据过期 / 用户错误。每一步写入**学习事件账本**（learning event ledger），可串联一次"学到的东西"从哪条会话、哪个错误、哪个假设、哪次门控、哪次晋升而来。

### 9.3 provenance 与防污染

- 记忆按来源分级打标：`用户确认 / 模型生成未确认 / 纠错 / 拒答`。未确认与派生的记忆**绝不成为权威口径**。
- 离线 Dreaming 管道与在线同闸：未批准口径引用次数必须为 0（运行时断言）。
- 三类信号分级：① 查询被拒/失败 = 安全负例，进 Tier1/2；② 澄清选择 = 显式 ground truth；③ 用户说"数字不对" = 危险信号，只路由到 Tier3 人工审批，不得被 Dreaming 自动归纳成正例。

### 9.4 三档写回（修正边界）

- **Tier1 呈现层**：只改呈现/排序/措辞，绝不改语义解析、查询结构或数字（可自动 + TTL/回滚）。
- **Tier2 检索/模板**：过金标准回归 + 影子灰度；但**同义词/别名是语义模型一部分，等同 Tier3 须审批发版**。
- **Tier3 口径/指标/映射**：业务责任人审批，发新版本。
- Tier2/3 需有降级/撤销通道：坏同义词/模板晋升后可自动下架。

### 9.5 金标准与指标

- 金标准每条标注**依赖的语义模型版本**；口径改动同步重签金标准，防止旧金标准卡死晋升。
- "近错题集"必须**冻结**才能跨轮对比。
- 度量用行为结果，并配反向/防作弊指标：同词多义静默选错率=0、未批准口径引用=0、误拒率与正确拒答率分开、金标准对生产流量覆盖率、Dreaming 提案采纳/驳回率、学习事件计数。首期不改权重。

## 10. 安全、审计、供应链（补缺口）

- 全内网离线；本地 vLLM 不对外暴露，仅语义网关内部调用；模型权重带来源/哈希/签名校验与许可证清单。
- 只读账号权限面明确：仅 SELECT 于 ~50 业务表 + 必要 sys_* 只读表；**禁 COPY TO / pg_write_server_files / dblink / postgres_fdw / lo / 临时表 / SECURITY DEFINER 函数**，负例测试覆盖。
- 审计：记录问题、阶段、候选、澄清、SemanticQuery、SQL+参数、MCP 调用、结果哈希、as_of 快照、引擎版本、拒答原因、核对器决策、答案、操作者、时间、traceId；追加写 + 哈希链，链头锚定独立可信存储，密钥分域托管；审计写入先于答案返回。
- 许可证白名单（Apache-2.0/MIT/BSD/PostgreSQL）；模型权重/字体/底图单独审；AGPL 不默认进交付。
- 口令整改：环境变量/密钥服务 + 轮换 + 清理历史明文。

## 11. 多业务扩展（承认被低估的耦合）

领域包 = manifest + stages + concepts + lexicon + measures + scope-mapping + geometry-scope + sql-bindings + mcp-bindings + tests + owners。新增领域不改核心引擎，但把以下从"命名预留"升级为**结构化一等对象**：

- 单位：无量纲/换算/禁止不同单位求和（默认只允许同单位聚合，跨单位须显式换算绑定）。
- 时间：支持双时态/区间语义（as_of + 有效区间），不只单一 as_of。
- 空间：SRS 作为概念/绑定的一等属性，几何语义层显式记录 CRS。
- 实体对齐：预留结构化实体对齐机制（跨域同一实体不同主键/命名）。
- 范围：ScopeMapping 不锚死 RuoYi dataScope(1..5)，抽象为可插拔的策略接口，允许对象级/空间/权限有效期的范围表达。

`orbit_agent`（8 表）作为第二个领域包的真实测试例，而非仅"动机"。

## 12. 测试与验收（补强）

- 语义模型：schema/SHACL 零错误；每度量必有绑定+Spec+金标准；关系图连通、无未声明 join；grain 校验通过；无未声明 IRI。
- 执行：混合计划端到端（SQL→MCP→merge）金标准；SQL 只读白名单、参数化、超时/行数/几何数上限；MCP 只读白名单（sync/dist 不可见）、幂等、异步轮询。
- 授权负例：跨部门/跨租户/几何越界/无映射 fail-closed/多表 JOIN 每表 scope/分子分母同 scope；只读账号写操作被拒；危险函数被禁。
- 防编造：派生数白名单、中文数词/单位换算、间接提示注入负例、核对器确定性。
- 审计：问题→消歧→查询→结果→答案全链可验，哈希链锚定外部，先落盘后返答。
- Dreaming：新旧快照金标准+冻结错题集对比，准确率不回归才晋升；未批准口径引用=0。
- 性能：实施期真实只读库压测定阈值，分项记录模型解析/执行/渲染；不达假数据。

## 13. 风险与待业务确认（剩余非技术项）

- 范围映射与几何范围：RuoYi 部门/角色 → 域表 region/task/unit/geometry 的逐表规则需业务签字。
- 空间指标 Spec：覆盖率/补充/漏洞等公式与边界需业务从历史会话确认后固化为金标准。
- RuoYi 令牌校验方式（JWT 公钥 or 可信网关注入）需运维确认。
- 数据时效（as_of）与是否只读副本隔离，按负载定。
- 本地 vLLM 解析精度低于云端强模型（98.2% 是云端参考值，不作为本地验收基线），语义层需做得更厚 + 兜底拒答。

## 14. 外部参考

- 语义层/ChatBI：[Wren AI](https://github.com/Canner/WrenAI)、[SuperSonic](https://github.com/tencentmusic/supersonic)、[Dataherald](https://github.com/Dataherald/dataherald)、dbt MetricFlow（0.209.0 起 Apache-2.0，[说明](https://atlan.com/know/ai-agent/semantic-layer/metricflow-apache-2-license-dbt-semantic-layer/)）。
- Agent/记忆：[LangGraph](https://github.com/langchain-ai/langgraph)、[Anthropic memory 研究](https://www.anthropic.com/research/components-of-agent-memory)、[sleep-time compute](https://arxiv.org/abs/2504.13171)、[CL-Bench](https://browse-export.arxiv.org/abs/2606.05661)。
- Python 语义栈：[RDFLib](https://github.com/RDFLib/rdflib)（BSD-3）、[Oxigraph](https://github.com/oxigraph/oxigraph)（Apache-2.0）、[pySHACL](https://github.com/RDFLib/pySHACL)（Apache-2.0）、[FastAPI](https://github.com/fastapi/fastapi)（MIT）、[asyncpg](https://github.com/MagicStack/asyncpg)（Apache-2.0）。
- MCP：[python-sdk](https://github.com/modelcontextprotocol/python-sdk)（MIT）、[FastMCP](https://github.com/PrefectHQ/fastmcp)（Apache-2.0）。
- RuoYi：[数据权限](https://github.com/bkywksj/ruoyi-plus-uniapp-docs/blob/93397719a9786957cbba8e33404e9eb699bd60ef/src/content/docs/practices/features/data-permission.md)、[核心实体](https://ruoyi.plus/backend/modules/system/core.html)。

## 15.5 与《DeepAgents+本体设计规格 v0.4》合并（v4 增补）

来源：`C:\Users\30733\WorkBuddy\automation-2026-06-10-22-50-29\遥感影像统筹-DeepAgent与本体智能问数路线可行性与设计规格.md`（v0.4，更聚焦领域与工程落地）。

**采纳项（对本设计是实质补强）**：

1. **LinkML（Apache-2.0）作为本体单一事实源**，替代"YAML+pySHACL"：LinkML 编译生成 Pydantic / SQL DDL / JSON Schema / SHACL / OWL2，杜绝多份手工漂移；离线校验主轨 = LinkML Pydantic + 参数化 SQL 断言，pySHACL 降为可选补充轨（不做实时 SHACL，不做 RDF 往返）。
2. **确定性归因优先闭合（新增分支 B）**：两期对比先三分流——形态 0 口径/分母变更假象（同口径重算剥离）、形态 A 存量真倒退（`loss_geom=ST_Difference` 非重叠切分）、形态 B 增量进度缺口（互斥链路状态桶）；全部 PostGIS 差集+分桶，零 LLM 算数。只有残差超标/非结构化证据缺口/规程争议才升级补证子图，且补证**不改数字**。
3. **面积口径铁律**：CRS 铁律（EPSG:4490 几何做拓扑叠加，面积统一 geography 椭球或固定等积投影，禁 `ST_Area(geometry)` 当平方米）；处理顺序铁律（先质量过滤有效景→融合去重→裁剪分母→算面积）；商业/公益/合计勾稽恒等式 `A_comm + A_pub − A_overlap = A_total_union`；两期物化同源、固定 `grid_size`、<10 m² 碎屑单列桶。
4. **sqlglot（MIT）AST 白名单网关**：SELECT/WITH 白名单、禁多语句/DDL/DML/危险函数、强制 LIMIT、服务端注入行列权限 + PG RLS 双保险。
5. **RLS 连接池铁律**：显式事务内 `SET LOCAL app.current_user_id / app.allowed_zones`，禁不带 LOCAL 的 SET，账号禁 `BYPASSRLS`，Checkpointer 与重空间查询分角色独立连接池。
6. **内部工具纯 Python 优先、MCP 薄包装**（替代本设计的"MCP 主通道"）：工具实现为参数化纯函数供 pytest 直测，仅跨进程/跨语言才 FastMCP 薄包装。
7. **受限 DeepAgents 子图 + 去留门禁**：复杂开放归因用 LangGraph 外层 + 受限 DeepAgents 子图（`deepagents==0.7.56` 锁版本），按统计门禁（≥200 独立 A/B 裁决集 + 440 CI 回归集分离、点估计≥10pp 且 90% CI 下界>0、全链路 Token/延迟≤1.5倍、故障 0 幻觉、安全一票否决）实测去留，落选平替轻量 `create_agent`。
8. **12 个核心本体类 + PG 物理映射**（卫星平台/产品/任务/景/批次/质检/工单/分发/统计区/面积口径/规程/授权），通用关系边表 + 递归 CTE（depth≤3）。
9. **测试 rigour**：CI 黄金回归集 440 条 + 独立 A/B 裁决集 ≥200 条，配对 bootstrap 90% CI，统计功效验算。
10. **国产化/信创 + 许可证边界**：开源 PG/PostGIS 跑在信创 CPU/OS（鲲鹏/飞腾/海光 + 麒麟/UOS）；PostGIS GPL-2.0 作为独立数据库服务（不静态链接）；openGauss 备选需过空间兼容基准；MinerU 3.1.0+（Apache-2.0，禁旧 AGPL）；OR-Tools CP-SAT（二期排期）。

**冲突裁定（专家决定，不再问）**：

- "MCP 作为空间主通道" → 改为"内部纯 Python 函数优先，MCP 仅跨进程薄包装"。
- "YAML + pySHACL" → 改为"LinkML 单一事实源"。
- "纯 LangGraph" → 改为"LangGraph 外层 + 受限 DeepAgents 补证子图（带去留门禁）"。
- "一期六阶段全覆盖" → 语义层仍按六阶段建模，但**一期端到端场景 = 亚米主时相覆盖统计与批次核查归因**（数据最齐、口径最重），其余阶段端到端验证后置；二期多星统筹排期（CP-SAT）。

**对 M0 计划的影响**：M0 计划需从"泛化语义层 + SQLite"重写为"覆盖统计 + 归因"场景，技术栈改为 LinkML + PostGIS + sqlglot + 纯 Python 工具 + 面积口径铁律 + 确定性归因 DAG。

## 15. 关键机制落地规格（回应"是否只贴标签"）

本节把此前仍停留在"决策/方向"级的问题补到"机制/算法"级。

### 15.1 混合查询计划 IR（F1 落地）

`SemanticQuery` 内含一个显式计划，而不是"SQL 或 MCP"二选一：

```
SemanticQuery = {
  context:  {domain, stage, role, tenantId, asOf},
  measures: [...], dimensions: [...], filters: [...],
  plan: {
    phase1_sql: {
      targets:  [EntityRef...],        // 例：task_area / geo_county_task / time_slice
      predicate: <编译器生成的参数化 SQL，含强制 scope 过滤>
    },
    phase2_mcp: {
      tool: "analyze" | "group_stats",
      input: { keys: <phase1 输出的键集合>, params: {...} },
      outputSchema: { joinKey: "region_code" | "time_slice", metrics: [...] }
    },
    phase3_merge: {
      join: { phase2.outputKey → 维度 },  // 结果按 region_code/time_slice 对齐回维度
      aggregate: [...]
    }
  }
}
```

**阶段参数协议**：phase1 输出"实体键 + 时间片 + 区划码"三元组列表；phase2 以该列表为 MCP 入参；phase3 用同一 joinKey 把 MCP 输出对齐回维度，再聚合。三者同属一次可重放计划，审计记完整计划而非只记最终 SQL。

### 15.2 关系与粒度模型（F3 落地）

- **Relationship/Join**：`{subject, object, joinKey: [{left, right}], cardinality: 1:1 | 1:N | M:N, joinType: inner | left}`。连接键来自语义模型声明，编译时不猜测。
- **Grain**：每个 Measure 声明 `grain = {entity, uniqueKey}`。例：`scene_cnt` 的 grain=`(filename)`；`coverage_area` 的 grain=`(region_code, time_slice)`。
- **Grain 校验（防扇出重复计数）**：编译聚合时，若 GROUP BY 键不含某 measure 的 `grain.uniqueKey`，且该 measure 经 M:N 关系，则编译器做**扇出因子检查**——对比 join 前后行数与 `uniqueKey` 去重计数，不一致即判为扇出错误，拒绝或强制显式去重，不把多对多扇出行数当真。

### 15.3 学习引擎运行时（fatal1 落地）

闭环每步落到可执行组件：

- **HypothesisGenerator（假设生成器）**：输入=根因分类 + 证据集；输出=draft 候选修正（同义词/模板/绑定/范围映射，标记 `draft`，不生效）。可枚举根因（如"词未收录"）用确定性规则直接生成候选，不可枚举的用本地 LLM 在只读沙箱产出。
- **ShadowEvaluator（影子灰度）**：在同一语义层加载"候选集 vs 当前版本"，在**冻结金标准 + 冻结近错题集 + 脱敏采样生产流量**上各跑一遍，产出差分指标。
- **Gate（门控）**：晋级阈值硬性化为——金标准准确率不降、冻结错题集复发率不升、未批准口径引用=0、澄清率不升；任一不满足即不晋级。
- **RecurrenceCheck（复发检查）**：晋升后默认按 7 天监控同一错误类别出现频率，超阈值自动降级/下架并写学习事件账本。
- 全程写 `learning event ledger`，每条含证据会话/错误/根因/假设/影子结果/门控/晋级/复发，形成可审计的"学到一条经验"的完整链。

### 15.4 派生数白名单（D7 落地）

核对器允许的派生运算与判定规则：

- 集合内：`count / distinct_count / sum / avg / min / max`，须来自同一结果列且度量声明允许。
- 跨单元格：`ratio(a/b, b≠0)`、`difference(a-b)`、`percent(a/b*100)`，a、b 都必须来自结果集。
- 变换：`round`（精度来自度量声明）、`unit_conversion`（须命中语义模型里的换算绑定）。
- 中文数词先归一化为数值再比对。
- 不在白名单的模型自产数字 → 删除该句；删后句子无意义 → 整体退回模板化答案。

### 15.5 几何范围执行方式（D6 落地，选定）

- **SQL 空间谓词优先**：对有几何列的表，scope 过滤在 SQL 阶段注入 `ST_Intersects(geom, scope_geom)`，`scope_geom` 来自用户的区划/任务区几何。
- 无几何列但走 MCP 的指标，MCP 结果层再按 GeometryScope 过滤兜底。
- fail-closed：无 GeometryScope 声明的空间表/指标一律拒绝。
