# CompetitorRadar 项目执行方案

> 更新日期：2026-08-13
> 状态：P0 ✅、P1 ✅ 已完成；当前进度在 P2

---

## 1. 结论先行

核心分析链路（采集 → 6 维度分析 → 报告）**已跑通并在真实使用**（3 天产出 13 份报告）。
当前瓶颈不是功能数量，而是**可靠性欠账**：监控预警功能无法跨重启存活、编排重试形同虚设、无版本控制。
本方案的主线：**先保命，再补核心缺陷，最后做体验增强。**

---

## 2. 现状盘点（2026-08-13）

### 2.1 可用能力

| 模块 | 状态 | 说明 |
|------|------|------|
| 分析编排（LangGraph） | ✅ 可用 | collect → analyze → report，部分竞品采集失败可继续 |
| REST API | ✅ 可用 | analyze / monitor / reports 三组接口，健康检查全绿 |
| 报告生成 | ✅ 可用 | Markdown 报告 + 结构化数据入库 + PDF 导出 |
| Web UI | ⚠️ 基本可用 | 单文件 HTML，见 `docs/ui-review.md` 的改进清单 |
| 变化检测规则 | ✅ 逻辑完整 | 价格 / 新功能 / 舆情 / 融资四类规则 |
| 飞书 / 钉钉推送 | ✅ 已实现 | 未实测（需配置 Webhook） |
| Dify 集成 | ⚠️ 有 DSL 文件 | 实际联动效果未验证 |

### 2.2 基础设施

- Docker Compose：fastapi-app + qdrant 运行中；复用 Dify 的 PostgreSQL / Redis
- `celery-worker` 在 compose 中定义但**未启动**，`celery_tasks.py` 是空壳（任务实际走 FastAPI BackgroundTasks）
- 数据库表由 `Base.metadata.create_all` 创建，`alembic/versions/` 为空（无迁移文件）
- 本地无 Python venv，测试需进容器跑（容器已装 dev 依赖）

---

## 3. 本次会话已完成（2026-08-13）

| # | 事项 | 状态 |
|---|------|------|
| 1 | **git 版本控制**：init + 初始提交（`85d934f`）；`.gitignore` 补充排除 `backup_*.sql` | ✅ 完成 |
| 2 | **修复 orchestrator 重试死代码**：条件路由增加回环边（collect/analyze/report 节点失败后可回自身重试），重试耗尽才进错误分支；同步修正 docstring 与实现不符的描述 | ✅ 完成，待集成验证 |
| 3 | **监控任务持久化**：新增 `monitor_jobs` 表（建表已确认执行）；`SchedulerService` 支持启动时从数据库恢复任务与历史快照；创建/删除监控同步写库；每轮执行后快照落库 | ✅ 完成，待集成验证 |
| 4 | 测试更新：monitor API 测试改用 AsyncMock；新增 `tests/test_orchestrator.py`（重试路由 + 变化检测 17 个用例） | ✅ 完成，待运行 |

**未完成（被中断）**：
- 容器内跑完整 pytest 套件
- 监控跨重启存活的 E2E 验证（建监控 → 重启 → 确认恢复 → 清理）
- 以上改动的 git 提交

---

## 4. 路线图

### P0 — 收尾验证（✅ 已完成，commit `20ac45e`）

1. ✅ 容器内完整测试套件通过（47/47，后增至 49/49）
2. ✅ E2E 验证监控持久化：建监控 → 重启 → 恢复（`Restored 1`）→ 清理
3. ✅ 提交 git
4. 顺带修复：collector 错误聚合 bug（失败竞品污染下游分析）、测试环境脱离真实数据库

**验收标准达成**：测试全绿；监控任务重启后存活；git 历史清晰。

### P1 — 架构清理与一致性（✅ 已完成）

1. **Celery 补全**（已选：补全方案，commit `10768dd`）：
   - `run_monitor_task` 在 worker 进程执行完整监控轮次，调度器只投递
   - 历史快照以 DB 为唯一基线（跨进程无共享内存），修复首轮融资误报
   - 监控默认模型改用配置的主模型（修掉硬编码 gpt-4o-mini 的 401）
2. **API 鉴权闭环**（已选：UI 支持 API Key）：header 输入框 + localStorage，所有请求带 `X-API-Key`，PDF 改 blob 下载
3. **README 对齐**：✅ 已同步 Celery worker、鉴权、监控机制说明
4. 待办：`make test` 是本地命令但环境在容器内，测试要进容器跑（`docker compose exec fastapi-app pytest tests`）

### P2 — 可靠性增强（进行中）

1. ✅ **报告图片本地化**（commit 待定）：`image_service` 在报告生成时下载远程截图到本地（`reports_data` 卷），重写为 `/api/v1/reports/{id}/images/...`；新增图片服务接口（含路径穿越防护）；E2E 已验证（Firecrawl 签名截图 → 本地 PNG/SVG，0 远程残留）
2. ✅ **任务可观测性**：新增 `GET /api/v1/analyze/tasks`（状态过滤 + 错误信息）；UI 刷新后恢复进行中任务（5s 轮询）、展示最近失败任务；顺带完成 ui-review 第一批 XSS 转义
3. ✅ **通知渠道实测**：飞书自定义机器人 Webhook 已配置（关键词"竞品"）。验证：curl 直连 `StatusCode:0` + 应用代码路径投递 `HTTP 200`（交互卡片），`FEISHU_WEBHOOK_URL` 已写入 .env（gitignored）
4. ✅ **PDF 导出质量**：导出前把本地图片 URL 解析为文件路径（weasyprint base_url），PDF 已确认嵌入图片（199KB，含 /Image 对象）

### P3 — 体验与扩展（进行中）

1. ✅ **Web UI 改进**：监控管理界面（创建/列表/删除，commit `b0ac275`）、XSS 修复（P2 完成）；剩余表单交互优化见 `docs/ui-review.md`
2. ✅ **Dify 对话流实测与调优**（commit 待定）：
   - 实测结论：Dify 容器 → competitor-radar-api 连通性 OK（HTTP 200）；工作流逻辑合理（意图识别→参数提取→HTTP 调 analyze→进度/报告查询）
   - **已修**：① 三个 HTTP 节点加 `X-API-Key: {{#env.API_KEY#}}` 头 + 新增 API_KEY 环境变量（此前 no-auth，启用 API_AUTH_KEY 后必然 401）；② 默认 base URL 从 `host.docker.internal:8000` 改 `competitor-radar-api:8000`；③ 参数提取默认模型 `gpt-4o` → `deepseek-v4-flash`（避免 OpenAI 占位 key）；④ 清理简单版 DSL 的两处乱码（`全?位分析`）
   - **遗留**：a) workflow_export.yml 的 edges 不完整（check_status/get_report/list_reports 节点已定义未接线，注释写"只处理 analyze"但 check_status 也没接）；b) 两个 DSL 文件重复（同一 app 两个版本，建议保留一个）；c) Dify 侧 LLM 节点用 openai/gpt-4o-mini，需在 Dify 控制台配置可用模型；d) 是否已导入 Dify 未知（控制台需登录态）
   - **需用户在 Dify UI 完成**：导入 DSL → 环境变量填 API_KEY → 配置模型 → 跑一次对话验证
3. ✅ **知识库利用率评估**（2026-08-13 抽查）：
   - RAG 链路通（analyzer 检索 + 注入 prompt），但**实际价值有限**：仅 3 条种子行业报告（2024 SaaS/AI 泛数据）；抽查格力空调报告 0 处行业背景引用——LLM 对无关背景会忽略，"注入"接近仪式
   - **检索缺陷**：① 3 个查询无去重，返回同一 3 篇报告（声称"9 snippets"实为 3 篇×3 遍，浪费 token）；② `score_threshold=0.0` 无相关性门槛；③ `competitor_profile`（占库 84%，32 条）只在 industry_report 为空时才检索，而种子报告总会命中 → 竞品档案只写不读
   - **改进已实施**（commit 待定）：① 检索去重（3 篇×3 遍 → 唯一片段）+ 本地/后端双重阈值 0.5 + 结果上限 6 条；② 竞品历史档案反哺（再次分析的竞品注入上次档案，真实验证 4 条唯一片段含 Mermaid 历史档案）；③ 报告模板指令泄漏清理（prompt 警告 + 后处理剥离占位符）
   - 种子数据时效更新：待办
4. ⏳ **多 worker 扩展前提**：调度器与后台任务的单实例约束需先解决（调度器迁出 API 进程或换分布式锁）

---

## 5. 风险与注意事项

| 风险 | 影响 | 对策 |
|------|------|------|
| `.env` 含全部 API Key 且明文在磁盘 | 泄露即资损 | 已排除 git；不要复制到任何文档/聊天；考虑换用 Docker secrets |
| 单 worker 约束（调度器在 API 进程内） | 不能随意扩副本 | README/运维文档明示；扩容前先做 P3-4 |
| `backup_20260812.sql`（374KB）留在项目目录 | 含业务数据 | 已排除 git；建议移出项目目录或加密存放 |
| 图内 checkpoint 用 MemorySaver | API 崩溃时运行中任务丢失（结果未入库） | 当前可接受；若任务时长/并发上升再换 PostgresSaver |
| 监控成本 | 每个监控每轮跑完整 LLM 分析 | 监控任务已默认轻量模型；cron 频率按需设置 |

---

## 6. 不在本方案范围内的事

- 多租户 / 用户体系
- 前端框架化重构（当前单文件 HTML 够用，重写成本不划算）
- 更换 LLM 编排框架
