# CompetitorRadar 项目执行方案

> 更新日期：2026-08-13
> 状态：P0 部分完成，验证收尾中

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

### P0 — 收尾验证（下一步，预计 0.5 天内）

1. 容器内运行完整测试套件，确认无回归
2. E2E 验证监控持久化：
   - `POST /api/v1/monitor` 建一个测试监控
   - 重启 `fastapi-app` 容器
   - `GET /api/v1/monitor` 确认任务恢复、`next_run` 正常
   - 删除测试监控，确认库中记录同步删除
3. 验证通过后提交 git（一个独立 commit）

**验收标准**：测试全绿；监控任务重启后存活；git 历史清晰。

### P1 — 架构清理与一致性（1-2 天）

1. **Celery 取舍**（二选一，倾向 B）：
   - A. 补全 `celery_tasks.py`，把监控触发的分析迁到 Celery，启动 worker
   - B. 从 compose 删除 `celery-worker` 服务，删掉空壳模块，README 同步删掉相关描述
   - 理由：单实例 + BackgroundTasks 当前够用，保留半成品只会误导
2. **API 鉴权闭环**：`api_auth_key` 一旦设置，Web UI 会全面 401。要么 UI 支持携带 Key，要么明确 UI 路由白名单策略
3. **README 与实现对齐**：模型名称示例（gpt-4o）、make 命令、架构图与实际配置核对一遍

### P2 — 可靠性增强（2-4 天）

1. **报告图片本地化**：Firecrawl 截图 URL 带签名过期时间（约 2 周），过期后报告图片全挂。采集阶段下载图片到本地存储（已有 `reports_data` 卷），报告引用本地路径
2. **任务可观测性**：任务列表接口（含 failed 任务与错误原因）、失败告警；UI 展示进行中任务，解决"刷新页面丢失进度"问题
3. **通知渠道实测**：配置飞书/钉钉 Webhook，跑通一次真实告警
4. **PDF 导出质量**：中文渲染验证（weasyprint 已装依赖）、报告内临时 URL 在导出前替换

### P3 — 体验与扩展（按需）

1. Web UI 改进（详见 `docs/ui-review.md`）：监控管理界面、XSS 修复、表单交互优化
2. Dify 对话流实测与调优
3. 知识库（Qdrant）在分析中的实际利用率评估：当前 36 个 points，确认 collector/analyzer 是否真的在用
4. 多 worker 扩展前提：调度器与后台任务的单实例约束需先解决（调度器迁出 API 进程或换分布式锁）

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
