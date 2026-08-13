# 🔍 CompetitorRadar — 智能竞品分析助手

> 基于 Dify + LangChain + LangGraph + Firecrawl 的多维度竞品分析系统。

自动采集竞品信息 → 6 维度深度分析 → 生成结构化报告 → 定时监控与变化预警。

---

## 🏗 架构

```
┌─────────────────────────────────────────────────────────────┐
│                      Dify Web UI                           │
│              对话式交互 / 工作流触发                          │
└──────────────────────────┬──────────────────────────────────┘
                           │ HTTP
┌──────────────────────────▼──────────────────────────────────┐
│                   FastAPI (app/)                            │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌────────────┐ │
│  │ Collector │─▶│ Analyzer │─▶│  Report  │  │  Scheduler │ │
│  │   Agent   │  │  Agent   │  │  Agent   │  │  Service   │ │
│  └─────┬─────┘  └────┬─────┘  └────┬─────┘  └─────┬──────┘ │
│        │              │              │              │        │
│  ┌─────▼──────────────▼──────────────▼──────────────▼────┐  │
│  │              LangGraph Orchestrator                   │  │
│  │     START → collect → analyze → report → END         │  │
│  └──────────────────────────────────────────────────────┘  │
└──────┬──────────┬──────────┬──────────┬─────────────────────┘
       │          │          │          │
┌──────▼──┐ ┌─────▼───┐ ┌───▼────┐ ┌──▼──────────┐
│Firecrawl│ │ Tavily  │ │ Qdrant │ │ PostgreSQL  │
│  网页抓取│ │ 搜索   │ │  向量库 │ │   关系数据库  │
└─────────┘ └─────────┘ └────────┘ └─────────────┘
```

---

## 🚀 快速开始

### 前置条件

- **Dify** 已在本地 Docker Desktop 部署（复用其 PostgreSQL + Redis）
- Python 3.11+
- Docker Desktop 运行中
- API Key: OpenAI / DeepSeek / Qwen（至少一个）+ Firecrawl + Tavily

### 1. 配置环境变量

```bash
cp .env.example .env
# 编辑 .env，填入 API Key
```

必填：
- `OPENAI_API_KEY`（或 `DEEPSEEK_API_KEY` / `QWEN_API_KEY`）
- `FIRECRAWL_API_KEY`
- `TAVILY_API_KEY`

数据库和 Redis 默认复用 Dify 实例，无需额外配置。

### 2. 启动服务

```bash
make up
```

首次启动会：
1. 构建 FastAPI 镜像
2. 连接到 Dify 的 PostgreSQL 和 Redis（通过 `docker_default` 网络）
3. 启动 Qdrant 向量数据库
4. 启动 Celery Worker（执行定时监控的采集/分析/变化检测/通知）

### 3. 初始化数据库

```bash
make migrate    # 运行数据库迁移
make seed       # 导入行业知识库种子数据
```

### 4. 验证

```bash
curl http://localhost:8000/health
```

### 5. 运行演示

```bash
make demo
```

---

## 📡 API 文档

启动后访问:
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

### 核心接口

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/api/v1/analyze` | 触发竞品分析 |
| `GET` | `/api/v1/analyze/{id}` | 查询分析进度 |
| `POST` | `/api/v1/monitor` | 创建定时监控 |
| `GET` | `/api/v1/monitor` | 列出监控任务 |
| `DELETE` | `/api/v1/monitor/{id}` | 删除监控 |
| `GET` | `/api/v1/reports` | 历史报告列表 |
| `GET` | `/api/v1/reports/{id}` | 报告详情 |
| `GET` | `/api/v1/reports/{id}/pdf` | 下载 PDF |
| `GET` | `/health` | 健康检查 |

### 示例请求

```bash
curl -X POST http://localhost:8000/api/v1/analyze \
  -H "Content-Type: application/json" \
  -d '{
    "competitors": [
      {"name": "Notion", "url": "https://www.notion.so"},
      {"name": "Airtable", "url": "https://airtable.com"}
    ],
    "focus": "AI 功能和定价策略对比",
    "model": "gpt-4o"
  }'
```

---

## ⚙️ 配置说明

### 多模型切换

```bash
# .env
LLM_PRIMARY_PROVIDER=openai      # openai / deepseek / qwen
LLM_PRIMARY_MODEL=gpt-4o
LLM_FALLBACK_PROVIDER=deepseek   # 主模型失败自动切换
LLM_FALLBACK_MODEL=deepseek-chat
```

### API 鉴权

```bash
# .env
API_AUTH_KEY=your-secret-key   # 留空则关闭鉴权
```

设置 `API_AUTH_KEY` 后，除 `/health`、`/docs`、首页外的所有接口都需要鉴权，**两种鉴权方式**：

1. **Web UI（页面使用者）**：无需任何操作。后端在首页设置 `HttpOnly` 会话 Cookie，页面请求自动携带，Key 不暴露在页面中。
2. **外部调用（脚本 / curl / 集成）**：从 `.env` 的 `API_AUTH_KEY` 获取 Key，放在请求头：

```bash
curl -H "X-API-Key: <API_AUTH_KEY 的值>" http://localhost:8000/api/v1/reports
```

### 定时监控 Cron 表达式

```
0 9 * * 1    # 每周一上午 9:00
0 */6 * * *  # 每 6 小时
0 9 1 * *    # 每月 1 日上午 9:00
```

### 定时监控机制说明

- 监控任务配置与历史快照**持久化到 PostgreSQL**（`monitor_jobs` 表），容器重启后自动恢复
- 定时触发后，调度器把任务**投递到 Celery Worker** 执行：采集 → 分析 → 变化检测 → 快照落库 → 飞书/钉钉通知
- 变化检测规则：价格变动 >15%、新功能上线、评分变化 ≥1 分、融资/并购新闻
- 监控任务默认使用 `.env` 配置的**主模型**（`LLM_PRIMARY_MODEL`），非硬编码
- 创建监控：`POST /api/v1/monitor`；删除：`DELETE /api/v1/monitor/{job_id}`（Web UI 暂未提供入口，用 curl 或 Dify 调用）

### Makefile 常用命令

| 命令 | 说明 |
|------|------|
| `make up` | 启动所有服务 |
| `make down` | 停止所有服务 |
| `make logs` | 查看日志 |
| `make dev` | 本地开发模式（uvicorn --reload） |
| `make migrate` | 运行数据库迁移 |
| `make seed` | 导入知识库种子数据 |
| `make test` | 运行单元测试 |
| `make lint` | 代码检查（ruff + mypy） |
| `make format` | 代码格式化 |
| `make clean` | 清理临时文件 |
| `make demo` | 运行分析演示 |

---

## 📂 项目结构

```
competitor-radar/
├── app/
│   ├── main.py              # FastAPI 入口
│   ├── config.py            # Pydantic Settings
│   ├── database.py          # SQLAlchemy 异步引擎
│   ├── api/v1/              # REST API
│   │   ├── analyze.py       # 分析接口
│   │   ├── monitor.py       # 监控接口
│   │   └── reports.py       # 报告接口
│   ├── agents/              # LangChain/LangGraph Agent
│   │   ├── collector_agent.py
│   │   ├── analyzer_agent.py
│   │   ├── report_agent.py
│   │   └── orchestrator.py  # 主编排图
│   ├── tools/               # Tool Calling 工具
│   │   ├── firecrawl_tool.py
│   │   ├── tavily_tool.py
│   │   ├── app_review_tool.py
│   │   └── knowledge_base_tool.py
│   ├── models/              # SQLAlchemy ORM
│   ├── schemas/             # Pydantic Schema
│   ├── services/            # 基础设施服务
│   │   ├── llm_service.py
│   │   ├── vector_store_service.py
│   │   └── scheduler_service.py
│   └── prompts/             # Agent 提示词模板
├── dify/                    # Dify 集成文件
├── tests/                   # 单元测试
├── scripts/                 # 工具脚本
├── docker-compose.yml       # Docker Compose
├── Dockerfile
├── pyproject.toml
├── Makefile
└── .env.example
```

---

## ❓ FAQ

### Dify 网络不通？

确保 Dify 已启动且在同一 Docker 网络。检查网络名称：

```bash
docker network ls | grep docker_default
```

如果名称不同，修改 `docker-compose.yml` 中 `dify-net` 的 `name` 字段。

### Qdrant 连接失败？

检查 Qdrant 容器是否健康：
```bash
docker compose ps qdrant
curl http://localhost:6333/healthz
```

### 分析任务一直 pending？

查看日志：
```bash
docker compose logs -f fastapi-app
```

常见原因：LLM API Key 未配置、Firecrawl API 超时、PostgreSQL 连接失败。

---

## 📄 License

MIT
