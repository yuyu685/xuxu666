# Dify 接入 CompetitorRadar — 完整自助搭建指南

> 适用：本机 Dify 1.16（`D:\dify\dify\docker`）+ CompetitorRadar API（`d:\pj\competitor-radar`）
> 更新：2026-08-13

---

## 〇、当前已就绪的东西（不用再动）

| 项目 | 状态 | 说明 |
|------|------|------|
| Dify 容器 | ✅ 健康 | api / api_websocket / web / nginx 都 Up |
| websocket 修复 | ✅ | `REDIS_SOCKET_TIMEOUT=86400`（原 5 秒导致实时同步卡死） |
| 登录账号 | ✅ | 邮箱 `<你的Dify邮箱>` / 密码见对话记录（勿写进 git） |
| DSL 文件 | ✅ | `d:\pj\competitor-radar\dify\workflow_export.yml`（已预校验） |
| CompetitorRadar app | ✅ | 数据库里已存在（今天创建的） |
| 我们的 API | ✅ | `http://localhost:8000/health` → ok |

---

## 一、打开 Dify 并登录

1. 浏览器打开 Dify（`http://localhost` 或你部署时配置的端口）
2. 登录：**邮箱与密码见对话记录**（不写在此文档，防泄漏）

> 打不开？执行 `cd D:/dify/dify/docker && docker compose ps` 看容器是否都在 Up。

---

## 二、配置模型供应商（关键，LLM 节点要用）

Dify 的 LLM 节点默认填的是 `openai/gpt-4o-mini`，但你的环境用的是 DeepSeek/Qwen，**必须先在 Dify 里配好供应商**：

1. Dify 右上角头像 → **设置** → **模型供应商**
2. 找到 **DeepSeek**（或 Qwen/阿里云百炼）→ 填入你的 API Key（`d:\pj\competitor-radar\.env` 里的 `DEEPSEEK_API_KEY`）
3. 确认列表里能看到 DeepSeek 的可用模型（如 `deepseek-chat` / `deepseek-v4-flash`）

配好后记下你选用的模型名。

---

## 三、导入 DSL（如果 app 列表里没有 / 想重新导入）

1. Dify 工作室 → **创建应用** → **导入 DSL 文件**
2. 选择 `d:\pj\competitor-radar\dify\workflow_export.yml`
3. **如果导入对话框卡在"同步数据"**：不用管它，**刷新页面**，app 实际已创建（这是 Dify 前端已知 bug，后端已完成）

> 判断是否成功：刷新后应用列表里出现 CompetitorRadar。**认准今天创建的**（旧的 8-12 那个是简单版，别用）。

---

## 四、配置导入的 app（核心 3 步）

打开 CompetitorRadar app（进入编排/工作流页面）：

### 1. 填 API_KEY 环境变量
- 右上角 **环境变量**（或左侧"环境变量"）
- `API_KEY` 填：**`<competitor-radar .env 里的 API_AUTH_KEY 值>`**（见对话记录）
- 确认 `FASTAPI_BASE_URL` = `http://competitor-radar-api:8000`（默认已对，别改成 localhost）

### 2. 换 LLM 模型（5 个节点都要）
工作流里有 5 个 LLM 节点，逐个点开 → **模型** → 换成你在第二步配好的 DeepSeek 模型：
- `intent_recognition`（意图识别）
- `parameter_extraction`（参数提取）
- `format_progress`（格式化进度）
- `format_report_output`（格式化报告）
- `format_reports_list`（格式化报告列表）

### 3. 保存并发布
右上角 **发布**（先保存草稿也可测试，但正式用要发布）。

---

## 五、测试

发布后，在 app 的**预览/对话**里输入：

1. `分析 Figma 和 Canva`
   - ✅ 应返回：任务 ID + 竞品数量 + 分析重点
   - 等 2-5 分钟（真实采集+LLM分析）
2. `查询进度`
   - ✅ 应返回进度百分比/阶段
3. `查看报告`
   - ✅ 应返回报告摘要

---

## 六、故障排查表

| 现象 | 原因 | 处理 |
|------|------|------|
| 打开 app 一直"同步资料中" | websocket 服务异常 | 执行 `docker logs docker-api_websocket-1 --tail 20`，若见 `Cannot receive from redis` 说明修复没生效，重查 .env |
| LLM 节点报"模型不存在/未配置" | 模型供应商没配 | 回到第二步，确认 DeepSeek key 填了且模型可见 |
| HTTP 节点返回 401 | API_KEY 环境变量没填/填错 | 检查第四步第 1 条，值必须是 `.env` 里 `API_AUTH_KEY` 的值 |
| HTTP 节点超时 | FASTAPI_BASE_URL 错误 | 必须是 `http://competitor-radar-api:8000`（容器内网络，不是 localhost） |
| 对话返回"分析服务不可用" | 我们的 API 挂了 | 浏览器开 `http://localhost:8000/health` 看是否 ok |
| 意图识别不准 | 模型差/提示词 | 换更强的模型，或调整 `intent_recognition` 的提示词 |

---

## 七、常用命令

```bash
# 看 Dify 容器状态
cd D:/dify/dify/docker && docker compose ps

# 看 websocket 日志（排查实时同步问题）
docker logs docker-api_websocket-1 --tail 30

# 看我们的 API 日志
cd d:/pj/competitor-radar && docker compose logs -f fastapi-app

# 测试我们的 API（带鉴权头，KEY 见 .env 的 API_AUTH_KEY）
curl -H "X-API-Key: <API_AUTH_KEY>" http://localhost:8000/api/v1/reports
```

---

## 关键信息速查

> ⚠️ 以下均含真实凭据，**不写入此文件**，见对话记录：
> - Dify 登录邮箱/密码
> - API_KEY（= competitor-radar `.env` 的 `API_AUTH_KEY`）

- **FASTAPI_BASE_URL**：`http://competitor-radar-api:8000`
- **DSL 文件**：`d:\pj\competitor-radar\dify\workflow_export.yml`
- **我们的 API 地址**：`http://localhost:8000`
