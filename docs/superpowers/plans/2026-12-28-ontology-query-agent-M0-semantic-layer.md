# 政务智能问数平台 · M0 覆盖统计与确定性归因 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 建成一期最高风险垂直切片：版本化面积口径、PostGIS 有效覆盖物化、两期三形态归因、商业/公益/合计勾稽、只读 SQL 网关、确定性数字核对与歧义拒答；用一次性 PostGIS 测试库端到端验证。

**Architecture:** LinkML 是面积口径与核心实体单一事实源，Pydantic 负责加载与校验；所有面积与差集由 PostGIS 计算，顺序固定为“有效景过滤→融合去重→裁剪分母→面积”；对比先分形态 0/A/B，再输出闭合残差。M0 不接 LLM、DeepAgents、MCP、RuoYi 与真实 `ry-cloud`，只允许纯 Python 确定性函数和一次性测试库。

**Tech Stack:** Python 3.11+、LinkML、Pydantic v2、PyYAML、psycopg 3、sqlglot、PostgreSQL 18 + PostGIS 3.6（Docker 一次性测试库）、pytest

**Spec:** `docs/superpowers/specs/2026-12-27-ontology-query-agent-design.md`（重点：§6–§12、§15.5；面积与归因规则来自已合并的 v0.4 规格 §2.2、§3.4、§5.5）

## 里程碑路线图

- **M0（本计划）**：覆盖统计与确定性归因核心。
- **M1**：混合查询计划、既有 rsgap 的纯 Python 工具封装，跨进程时才加 MCP 薄包装。
- **M2**：RuoYi 身份与范围映射、事务内 `SET LOCAL`、行列权限与几何范围。
- **M3**：LangGraph 在线问数、澄清中断、FastAPI 与模板化回答；复杂补证子图按去留门禁决定是否使用 DeepAgents。
- **M4**：审计、长期记忆与 Dreaming 学习闭环。

## Global Constraints

- Python 3.11+，不引入 Java；不上 OWL DL 推理器、独立图库、Ontop/Jena。
- 不连接、更不写入真实 `ry-cloud`；测试只用一次性 PostGIS 容器与合成几何。
- 所有面积、覆盖率、差集与勾稽值 100% 由 PostGIS 计算；M0 不调用 LLM 生成数字、SQL 或原因。
- 空间顺序固定：**先按景级属性过滤有效景 → 融合去重 → 裁剪统计区 → 计算面积**。
- EPSG:4490 几何用于拓扑；面积使用 `geography` 或 AreaMetricSpec 指定的等积投影，禁止把 `ST_Area(geometry)` 的平方度当 km²。
- 两期对比必须同物化流水线、同 GEOS/`grid_size`；碎屑阈值默认单块 `<10 m²`，单列披露，不混入业务原因。
- `A_comm + A_pub - A_overlap = A_total_union`；输出固定包含商业星、公益星、合计并集、重叠面积四列。
- SQL 只读：sqlglot AST 仅允许 SELECT/WITH，禁多语句/DDL/DML/危险函数/SELECT INTO，强制 LIMIT。
- 口径二义必须澄清；无 Binding、无证据、残差未闭合不得硬答。
- 数字核对器为纯代码；正文任何数字必须来自结果集或 §15.4 白名单派生。
- 测试遵循增量 RED→GREEN→REFACTOR，不一次性先写完全部测试。

## Review Focus

1. 先把全部景合并再扣云量，导致有效面积错误 → Task 2 测试“重叠云景不能污染有效并集”。
2. `ST_Area(geometry)` 在 EPSG:4490 上返回平方度 → Task 2 测试必须命中 geography/等积投影分支并断言单位 km²。
3. 两期分母或口径版本变化被误判为覆盖倒退 → Task 3 测试必须先返回形态 0，禁止进入形态 A。
4. 商业星+公益星之和大于合计并集 → Task 5 测试重叠恒等式，禁止直接相加。
5. 结果文本含模型/数据库注入文本或无来源数字 → Task 5/7 测试不得改变查询、原因或正文数字。

---

### Task 1: 工程骨架、LinkML 面积口径与加载校验

**Files:**
- Create: `pyproject.toml`
- Create: `src/onto_query/ontology/area_metric.linkml.yaml`
- Create: `src/onto_query/ontology/loader.py`
- Create: `src/onto_query/ontology/types.py`
- Test: `tests/ontology/test_loader.py`

**Interfaces:**
- Produces: `load_area_metric_spec(path: Path) -> AreaMetricSpec`；`AreaMetricSpec` 字段固定为 `version: str`、`geometry_version: str`、`cloud_max: Decimal`、`off_nadir_max: Decimal`、`time_window: DateRange`、`required_quality: set[str]`、`product_levels: set[str]`、`area_method: Literal["geography","albers"]`、`grid_size_m: Decimal`、`sliver_threshold_m2: Decimal`、`rounding: int`。

- [ ] **Step 1: 写失败测试**：缺 `area_method`、负 `grid_size_m`、缺 `geometry_version` 均抛 `ValidationError`；合法 v1 fixture 加载后 `cloud_max == Decimal("20")`、`sliver_threshold_m2 == Decimal("10")`。
- [ ] **Step 2: 运行** `pytest tests/ontology/test_loader.py -v`，确认因模块/类型不存在而 RED。
- [ ] **Step 3: 建立最小工程与 LinkML schema，使用 `gen-pydantic` 生成/校核 Pydantic 类型，再实现加载器**；不手写第二套漂移的口径字段。
- [ ] **Step 4: 重跑同一测试，确认 GREEN；运行 `linkml-lint src/onto_query/ontology/area_metric.linkml.yaml`。**
- [ ] **Step 5: 提交**：`git add pyproject.toml src tests && git commit -m "add versioned area metric specification"`

### Task 2: PostGIS 有效覆盖物化与 CRS/勾稽铁律

**Files:**
- Create: `tests/docker-compose.postgis.yml`
- Create: `tests/fixtures/postgis/seed.sql`
- Create: `src/onto_query/spatial/schema.sql`
- Create: `src/onto_query/spatial/coverage.py`
- Test: `tests/spatial/test_coverage.py`

**Interfaces:**
- Consumes: `AreaMetricSpec`（Task 1）
- Produces: `materialize_coverage(conn: Connection, spec: AreaMetricSpec, as_of: date) -> CoverageSnapshot`；`CoverageSnapshot` 含 `snapshot_id`、`geometry_version`、`comm_area_km2`、`pub_area_km2`、`total_area_km2`、`overlap_area_km2`、`geom`、`as_of`。

- [ ] **Step 1: 启动一次性 PostGIS，写失败测试**：同一区域由商业星与公益星完全重叠覆盖，另有一景 `cloud=80` 不合格；断言总面积不被该云景增加、商业/公益/合计/重叠四列满足恒等式、面积单位 km²。
- [ ] **Step 2: 运行** `pytest tests/spatial/test_coverage.py -v`，确认因 `materialize_coverage` 未实现而 RED。
- [ ] **Step 3: 实现物化 SQL**：`ST_MakeValid` → 景级质量过滤 → `ST_Union` → `ST_Intersection(zone)` → `ST_Area(geom::geography)/1e6`；记录 `grid_size_m`、spec/geometry/as_of 版本。
- [ ] **Step 4: 重跑覆盖测试；新增断言：不允许走 `ST_Area(geometry)` 平方度路径；调用顺序在 SQL 文本与结果上均可验证。**
- [ ] **Step 5: 提交**：`git add src tests && git commit -m "materialize effective coverage with PostGIS"`

### Task 3: 两期三形态对比与口径影响剥离

**Files:**
- Create: `src/onto_query/attribution/compare.py`
- Create: `src/onto_query/attribution/types.py`
- Test: `tests/attribution/test_compare.py`

**Interfaces:**
- Consumes: `CoverageSnapshot`、`AreaMetricSpec`（Task 1/2）
- Produces: `compare_snapshots(previous: CoverageSnapshot, current: CoverageSnapshot, spec: AreaMetricSpec) -> Comparison`；`Comparison.form: Literal["caliber_change","stock_loss","progress_gap"]`；含 `raw_delta_km2`、`aligned_delta_km2`、`caliber_delta_km2`、`loss_geom`、`gain_geom`、`gap_geom`。

- [ ] **Step 1: 写失败测试**：① geometry_version 不同，即使面积下降也必须 `caliber_change`；② 同口径 `current < previous` 返回 `stock_loss`；③ 同口径未下降但问缺口返回 `progress_gap`。
- [ ] **Step 2: 运行确认 RED。**
- [ ] **Step 3: 实现分类与几何差集**：形态 0 计算 `caliber_delta = raw_delta - aligned_delta`；形态 A `loss_geom=ST_Difference(prev,cur)`；形态 B `gain_geom=ST_Difference(cur,prev)`、`gap_geom=ST_Difference(zone,cur)`。
- [ ] **Step 4: 重跑三形态测试，确认 GREEN。**
- [ ] **Step 5: 提交**：`git add src tests && git commit -m "classify coverage changes into three forms"`

### Task 4: 确定性原因切分、缺口状态桶与闭合残差

**Files:**
- Create: `src/onto_query/attribution/reasons.py`
- Create: `src/onto_query/attribution/closure.py`
- Test: `tests/attribution/test_reasons.py`

**Interfaces:**
- Consumes: `Comparison`（Task 3）
- Produces: `attribute_loss(comparison, cause_rows) -> AttributionResult`；`attribute_gap(comparison, status_rows) -> AttributionResult`；结果含 `buckets: list[ReasonBucket]`、`residual_km2`、`sliver_area_km2`、`closed: bool`、`evidence_ids: list[str]`。

- [ ] **Step 1: 写失败测试**：两个相交原因面必须按优先级非重叠切分；`<10 m²` 碎块只能进 `sliver_area_km2`；`residual = loss_area - Σreason_areas - sliver_area`；残差超 2% 时 `closed=False`，不得硬凑为 0。
- [ ] **Step 2: 运行确认 RED。**
- [ ] **Step 3: 实现 PostGIS 差集切分与互斥状态桶**：原因优先级固定为 `zone_removed → quality_tightened → quality_rejected → ledger_correction → other`；缺口状态固定为 `unplanned → not_acquired → processing_backlog → quality_rework → produced_not_distributed → outside_window`。
- [ ] **Step 4: 重跑测试，验证原因面两两不交、残差公式和证据 ID 透传。**
- [ ] **Step 5: 提交**：`git add src tests && git commit -m "close deterministic coverage attribution"`

### Task 5: sqlglot 只读网关与纯代码数字核对

**Files:**
- Create: `src/onto_query/sqlguard/gateway.py`
- Create: `src/onto_query/check/numeric.py`
- Create: `src/onto_query/check/reconcile.py`
- Test: `tests/sqlguard/test_gateway.py`
- Test: `tests/check/test_numeric.py`

**Interfaces:**
- Produces: `assert_read_only_select(sql: str, max_limit: int = 1000) -> Select`；`reconcile_four_values(comm, pub, overlap, total, tolerance=Decimal("0.000001")) -> None`；`NumericChecker.check(text: str, evidence: NumericEvidence) -> CheckResult`。

- [ ] **Step 1: 写失败测试**：`SELECT 1 LIMIT 1` 通过；`DROP TABLE`、`SELECT ... INTO`、多语句、无 LIMIT 均拒绝；`comm=50,pub=40,overlap=20,total=70` 通过勾稽；正文“合计 999 km²”在结果只有 70 时必须产生 violation 并移除该句。
- [ ] **Step 2: 运行确认 RED。**
- [ ] **Step 3: 实现 AST 白名单与数字抽取比对**：派生数仅允许 `ratio/difference/percent/round/unit_conversion`，单位统一 km²，中文数词先归一化；数据库文本只作为不可信值，不进指令或 SQL。
- [ ] **Step 4: 重跑测试，确认 GREEN。**
- [ ] **Step 5: 提交**：`git add src tests && git commit -m "guard read-only SQL and numeric evidence"`

### Task 6: 语义消歧、澄清与直达指标执行

**Files:**
- Create: `src/onto_query/semantic/registry.py`
- Create: `src/onto_query/semantic/query.py`
- Create: `src/onto_query/semantic/executor.py`
- Test: `tests/semantic/test_executor.py`

**Interfaces:**
- Consumes: `AreaMetricSpec`、`materialize_coverage`、`compare_snapshots`（Task 1–3）
- Produces: `resolve_meaning(term: str, stage: str) -> Meaning | ClarifyRequired | UnknownTerm`；`execute_metric_query(query: SemanticQuery, context: QueryContext) -> MetricResult`；`ClarifyRequired.candidates` 含各候选定义与阶段。

- [ ] **Step 1: 写失败测试**：同一 stage 的“月”同时命中任务时相和拍摄月份时必须 `ClarifyRequired`；未知词返回 `UnknownTerm`；无 Binding 的指标不可执行；明确选择后才允许生成 `MetricResult`。
- [ ] **Step 2: 运行确认 RED。**
- [ ] **Step 3: 实现语义注册表与执行器**：只从已批准 IRI 和 AreaMetricSpec 绑定选择函数；不接受调用方传函数名、表名、SQL 或权限参数。
- [ ] **Step 4: 重跑测试，确认 GREEN。**
- [ ] **Step 5: 提交**：`git add src tests && git commit -m "route clarified meanings to deterministic metrics"`

### Task 7: M0 端到端黄金场景与验收

**Files:**
- Create: `src/onto_query/answer/coverage.py`
- Test: `tests/integration/test_golden_coverage.py`

**Interfaces:**
- Consumes: Task 1–6 全部接口
- Produces: `answer_coverage_comparison(query: SemanticQuery, context: QueryContext) -> CoverageAnswer`；输出含 `conclusion`、`as_of`、`spec_version`、`geometry_version`、四列勾稽表、原因桶、`residual_km2`、`evidence_ids`、`needs_clarification`。

- [ ] **Step 1: 写失败黄金测试**：问题“package 1–3 累计有效覆盖相比上期怎么变了，主要原因是什么？”必须依次经过口径检查→形态判断→原因闭合→数字核对；输出四列齐全、版本/截止时间齐全、无来源数字为 0。
- [ ] **Step 2: 运行确认 RED。**
- [ ] **Step 3: 实现确定性答案组装**：只允许模板槽位填结果；残差未闭合时显示“未能完全解释”，禁止补证或编造；歧义时只返回澄清卡，不查数。
- [ ] **Step 4: 运行 `pytest -q`，要求全部通过；运行 `docker compose -f tests/docker-compose.postgis.yml down -v` 验证测试库可销毁。**
- [ ] **Step 5: 提交**：`git add src tests && git commit -m "add golden coverage comparison workflow"`
