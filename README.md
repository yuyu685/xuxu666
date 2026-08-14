# 🔍 CompetitorRadar — 智能竞品情报系统

> 基于 LangGraph + LangChain 的多维度竞品分析系统，从「报告生成器」演进为「持续竞品情报 + 决策支撑」。

自动采集竞品信息 → 6 维度深度分析 → 结构化报告 → 定时监控与变化预警 → 竞品档案沉淀。

---

## ✨ 核心特性

### 采集层
- **四级数据源降级**：Firecrawl → Tavily → 本地 httpx → Playwright 渲染（专治 JS 渲染 SPA）
- **熔断器**：数据源连续失败自动降级，避免空耗
- **数据质量评分**：功能/定价/口碑/公司/新闻五维度丰富度三档判定，含样本量阈值（定价 ≥2 价格点、口碑样本 ≥20、新闻 ≥2 条），报告如实标注「数据不足/偏浅」，高分缺维度不再误标「完整」
- **图片本地化**：报告远程图片下载到本地（证书异常站点自动降级重试），避免外链过期失效

### 分析层
- **6 维度分析**：功能对比 / 定价 / 口碑 / SWOT / 差异化机会 / 行动建议
- **失败重试**：LLM 调用瞬时错误自动重试，耗尽后任务正确失败（不生成空壳报告）
- **增量对比**：再次分析同一竞品，自动对比历史、突出增量变化

### 监控层
- **定时监控 + 变化预警**：价格/新功能/舆情/融资四类规则，跨重启存活
- **预警闭环**：检测到变化自动生成「影响判断 + 建议动作」，随飞书/钉钉推送
- **频率分层**：重要竞品高频监控
- **分布式锁**：多副本时调度器单实例运行 + 跨实例实时同步

### 资产层
- **竞品档案**：按竞品查看历史分析轨迹与关键指标演变（价格带/口碑正面率随时间对比）
- **结果缓存**：相同竞品集合短期重复分析复用已有报告（降成本）

### 企业化
- **周期周报**：汇总近 N 天竞品动态，LLM 生成周报推送
- **安全鉴权**：HttpOnly Cookie（页面免 Key）+ X-API-Key（外部调用），Key 不暴露页面

---

## 🏗 架构

```
┌──────────────────────────────────────────────────────────┐
│                       Web UI / Dify                       │
│                  对话式交互 / 管理界面                     │
└──────────────────────────┬───────────────────────────────┘
                           │ HTTP
┌──────────────────────────▼───────────────────────────────┐
│                       FastAPI (app/)                      │
│   Collector Agent → Analyzer Agent → Report Agent          │
│   ── LangGraph Orchestrator（节点失败自动回环重试）──       │
│   Scheduler Service（分布式锁 + 跨实例同步）               │
└──┬──────────┬──────────┬──────────┬───────────────────────┘
   │          │          │          │
┌──▼──────┐ ┌─▼───────┐ ┌▼───────┐ ┌▼──────────────────┐
│ Celery   │ │ Qdrant  │ │Postgres│ │ 数据源四级降级       │
│ Worker   │ │ 向量库   │ │ 关系库  │ │ Firecrawl→Tavily   │
│(监控执行) │ │         │ │        │ │ →httpx→Playwright  │
└─────────┘ └─────────┘ └────────┘ └──────────────────┘
```

---

## 🚀 快速开始

### 前置条件

- Python 3.12+ / Docker Desktop
- 本地 Dify 已部署（复用其 PostgreSQL + Redis，可选）
- API Key：DeepSeek / Qwen / OpenAI（至少一个）+ Firecrawl + Tavily

### 1. 配置环境变量

```bash
cp .env.example .env
# 编辑 .env，填入 API Key
```

必填：`DEEPSEEK_API_KEY`（或 `QWEN_API_KEY` / `OPENAI_API_KEY`）、`FIRECRAWL_API_KEY`、`TAVILY_API_KEY`

### 2. 启动服务

```bash
make up
```

首次启动会构建镜像（含 Playwright 浏览器）、连接数据库、启动 Qdrant 与 Celery Worker。

### 3. 初始化数据库与知识库

```bash
make migrate    # 建表
make seed       # 导入行业知识库种子数据
```

### 4. 验证

```bash
curl http://localhost:8000/health
```

浏览器打开 http://localhost:8000 进入 Web UI。

---

## 📡 API 概览

启动后访问 Swagger UI：http://localhost:8000/docs

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/api/v1/analyze` | 触发竞品分析 |
| `GET` | `/api/v1/analyze/{id}` | 查询分析进度 |
| `GET` | `/api/v1/analyze/tasks` | 任务列表（按状态过滤） |
| `DELETE` | `/api/v1/analyze/tasks/failed` | 清空失败任务 |
| `POST` | `/api/v1/monitor` | 创建定时监控 |
| `GET` | `/api/v1/monitor` | 列出监控任务 |
| `DELETE` | `/api/v1/monitor/{id}` | 删除监控 |
| `GET` | `/api/v1/monitor/alerts` | 监控警报（可按竞品过滤） |
| `POST` | `/api/v1/monitor/weekly-report` | 触发竞品周报 |
| `GET` | `/api/v1/reports` | 历史报告（可按竞品过滤） |
| `GET` | `/api/v1/reports/{id}` | 报告详情 |
| `GET` | `/api/v1/reports/{id}/pdf` | 下载 PDF |
| `GET` | `/api/v1/reports/{id}/images/{f}` | 报告本地图片 |
| `GET` | `/api/v1/competitors` | 已分析竞品列表 |
| `GET` | `/health` | 健康检查 |

### 示例：触发分析

```bash
curl -X POST http://localhost:8000/api/v1/analyze \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <API_AUTH_KEY>" \
  -d '{
    "competitors": [
      {"name": "Notion", "url": "https://www.notion.so"},
      {"name": "Airtable", "url": "https://airtable.com"}
    ],
    "focus": "AI 功能和定价策略对比",
    "model": "deepseek-v4-flash"
  }'
```

---

## ⚙️ 配置说明

### 多模型切换

```bash
# .env
LLM_PRIMARY_PROVIDER=deepseek      # openai / deepseek / qwen
LLM_PRIMARY_MODEL=deepseek-v4-flash
LLM_FALLBACK_PROVIDER=qwen         # 主模型失败自动切换
LLM_FALLBACK_MODEL=qwen3.8-max
```

### API 鉴权

```bash
# .env
API_AUTH_KEY=your-secret-key   # 留空则关闭鉴权
```

设置后有两种鉴权方式：
1. **Web UI**：后端设 `HttpOnly` Cookie，页面请求自动携带，**Key 不暴露页面**
2. **外部调用**：`curl -H "X-API-Key: <key>" http://localhost:8000/api/v1/reports`

### 数据源降级与开关

```bash
FIRECRAWL_ENABLED=true   # 额度用尽时可设 false，采集走 Tavily/httpx/Playwright
ANALYSIS_CACHE_HOURS=24  # 结果缓存时长（小时），相同竞品集合复用已有报告
```

### 定时监控 Cron

```
0 9 * * 1    # 每周一上午 9:00
0 */6 * * *  # 每 6 小时
0 9 1 * *    # 每月 1 日上午 9:00
```

监控任务持久化到 PostgreSQL，容器重启自动恢复；变化检测规则：价格 >15%、新功能上线、评分变化 ≥1 分、融资/并购。

### Makefile 常用命令

| 命令 | 说明 |
|------|------|
| `make up` / `make down` | 启动 / 停止所有服务 |
| `make logs` | 查看日志 |
| `make dev` | 本地开发模式 |
| `make migrate` / `make seed` | 数据库迁移 / 种子数据 |
| `make test` / `make lint` | 测试（107 用例）/ 代码检查 |
| `make format` / `make clean` | 格式化 / 清理 |

> 注：`make test` 在本地需有 Python 环境与依赖；实际开发中通常在容器内运行：
> `docker compose exec fastapi-app pytest tests`

---

## 📂 项目结构

```
competitor-radar/
├── app/
│   ├── main.py              # FastAPI 入口（含鉴权中间件 + 僵尸任务清理）
│   ├── config.py            # Pydantic Settings
│   ├── database.py          # SQLAlchemy 异步引擎
│   ├── ui.py                # 自包含 Web UI
│   ├── api/v1/              # REST API（analyze/monitor/reports）
│   ├── agents/              # LangGraph Agent（collector/analyzer/report/orchestrator）
│   ├── tools/               # 数据源工具（firecrawl/tavily/app_review/knowledge_base）
│   ├── models/              # SQLAlchemy ORM
│   ├── schemas/             # Pydantic Schema
│   ├── services/            # 基础设施服务
│   │   ├── llm_service.py           # 多模型切换
│   │   ├── scheduler_service.py     # 调度器（分布式锁 + 跨实例同步）
│   │   ├── vector_store_service.py  # Qdrant
│   │   ├── data_quality.py          # 数据质量评分
│   │   ├── circuit_breaker.py       # 熔断器
│   │   ├── analysis_cache.py        # 结果缓存
│   │   ├── change_advice.py         # 预警行动建议
│   │   ├── weekly_report.py         # 周期周报
│   │   ├── image_service.py         # 图片本地化
│   │   └── celery_app.py / celery_tasks.py
│   └── prompts/             # Agent 提示词模板
├── dify/                    # Dify 集成（DSL + 配置文档）
├── docs/                    # 项目文档（执行方案 + UI 审查）
├── scripts/                 # 工具脚本
├── tests/                   # 单元测试（107 用例）
├── docker-compose.yml / Dockerfile
├── pyproject.toml / Makefile
└── .env.example
```

---

## 🛠 技术栈

- **框架**：FastAPI + LangGraph + LangChain
- **数据库**：PostgreSQL（异步 SQLAlchemy）+ Qdrant（向量）
- **任务队列**：Celery + Redis + APScheduler
- **浏览器渲染**：Playwright（JS 渲染页面兜底）
- **报告**：Markdown + WeasyPrint（PDF）
- **部署**：Docker Compose

---

## ❓ FAQ

### Dify 网络不通？

确保 Dify 已启动且在同一 Docker 网络：`docker network ls | grep docker_default`，不一致则改 `docker-compose.yml` 的 `dify-net`。

### 采集数据源额度用尽？

系统会自动降级：Firecrawl 额度尽 → Tavily → 本地 httpx → Playwright 渲染。全部不可用时报告会如实标注「数据不足」，不会伪造数据。也可设 `FIRECRAWL_ENABLED=false` 主动跳过 Firecrawl。

### 分析任务一直 pending？

`docker compose logs -f fastapi-app` 查看日志。常见原因：LLM Key 未配置、数据源超时。服务重启时，中断的 running/pending 任务会自动标记为 failed（不再残留「进行中」）。

---

## 📄 License

[MIT](LICENSE)
