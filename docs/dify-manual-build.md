# Dify 手动搭建 CompetitorRadar 工作流（完整流程）

> 方式：在 Dify 画布上逐个拖节点搭建（**不导入 YAML**）
> 版本：Dify 1.16 / DeepSeek 模型
> 更新：2026-08-13

---

## 〇、目标

搭一个"对话式竞品分析助手"：用户说"分析 Figma 和 Canva"，Dify 调 CompetitorRadar API 启动分析，返回任务 ID，并支持查询进度/查看报告。

**分两阶段**：
- **核心版（必做）**：分析流程，8 个节点 → 跑通"分析 X 和 Y"
- **进阶版（可选）**：加进度查询、报告查看、报告列表

---

## 一、准备

### 1.1 确认模型供应商
右上角头像 → **设置** → **模型供应商** → 确认 **DeepSeek** 已配置且能看到 `deepseek-v4-flash`。
（没有就点 DeepSeek → 填入你的 API Key）

### 1.2 新建应用
1. 工作室 → **创建空白应用** → 应用类型选 **对话型应用（advanced-chat）** → 名称 `CompetitorRadar`
2. 进入编排页（画布）

### 1.3 配置环境变量（关键）
右上角 **环境变量** → 添加两条：
| 名称 | 值 | 类型 |
|------|-----|------|
| `FASTAPI_BASE_URL` | `http://competitor-radar-api:8000` | string |
| `API_KEY` | `<你的 API_AUTH_KEY>` | string |

> ⚠️ FASTAPI_BASE_URL 必须是容器名 `competitor-radar-api`，不是 localhost。
> 注：这是 Dify 侧的环境变量（供 HTTP 节点引用 `{{#env.xxx#}}`），与 CompetitorRadar 项目自己的 `.env` 无关。

---

## 二、核心流程：分析（8 个节点）

### 节点 1：开始（Start）
画布自带的开始节点，**不用改**。用户输入在模板里引用为 `{{#sys.query#}}`。

### 节点 2：参数提取（LLM）
点画布空白 → **＋** → **LLM** 节点：
- 节点名：`参数提取`
- **模型**：DeepSeek → `deepseek-v4-flash`
- **System 提示词**：
  ```
  你是参数提取器。从用户输入中提取竞品分析参数，只输出 JSON：
  {
    "competitors": [{"name": "竞品名", "url": "URL，未知则空字符串"}],
    "focus": "分析重点，默认'全方位分析'",
    "model": "deepseek-v4-flash",
    "need_url_confirmation": false
  }
  ```
- **User 提示词**：`{{#sys.query#}}`
- **结构化输出**（LLM 节点里打开开关，定义字段）：
  - `competitors`：数组
  - `focus`：字符串
  - `model`：字符串
  - `need_url_confirmation`：布尔
  - （输出以 `{{#参数提取.output.字段名#}}` 引用）

### 节点 3：URL 检查（if-else）
加 **条件分支** 节点：
- 节点名：`URL检查`
- 条件：`{{#参数提取.output.need_url_confirmation#}}` 等于 `true`

### 节点 4：请补URL（回答）
加 **回答** 节点，内容：
```
我找不到以下竞品的官网 URL，请按格式补充：竞品名: https://...
```
连到 `URL检查` 的 **是** 分支。

### 节点 5：调用分析API（HTTP）
加 **HTTP 请求** 节点：
- 节点名：`调用分析API`
- **方法**：POST
- **URL**：`{{#env.FASTAPI_BASE_URL#}}/api/v1/analyze`
- **请求头**：
  ```
  Content-Type: application/json
  X-API-Key: {{#env.API_KEY#}}
  ```
- **请求体**（JSON）：
  ```json
  {
    "competitors": {{#参数提取.output.competitors#}},
    "focus": "{{#参数提取.output.focus#}}",
    "model": "{{#参数提取.output.model#}}"
  }
  ```
- **超时**：连接 10 / 读取 300 / 写入 30
- 连到 `URL检查` 的 **否** 分支。

### 节点 6：API成功判断（if-else）
加条件分支：
- 节点名：`API成功判断`
- 条件：`{{#调用分析API.status_code#}}` ∈ `[200, 201]`
- 连在 `调用分析API` 后。

### 节点 7：分析已启动（回答）
内容：
```
✅ 竞品分析已启动！

任务 ID：{{#调用分析API.body.task_id#}}
竞品：{{#参数提取.output.competitors#}}
分析重点：{{#参数提取.output.focus#}}

预计 2-5 分钟完成。稍后输入「查询进度」查看状态。
```
连到 `API成功判断` 的 **是** 分支。

### 节点 8：服务异常（回答）
内容：
```
❌ 分析服务不可用：{{#调用分析API.body#}}
```
连到 `API成功判断` 的 **否** 分支。

### 核心版连线汇总
```
开始 → 参数提取 → URL检查
URL检查 [是] → 请补URL
URL检查 [否] → 调用分析API → API成功判断
API成功判断 [是] → 分析已启动
API成功判断 [否] → 服务异常
```

### 核心版测试
右上角 **发布** → 预览/调试输入：`分析 Figma 和 Canva`
预期：返回任务 ID + 竞品数量。**先跑通这个再往下。**

---

## 三、进阶：配置对话变量（跨轮次记住任务）

进度查询/报告查看需要在**多轮对话间**记住 task_id / report_id，用 Dify 的**对话变量**。

1. 顶部/左侧 **对话变量**（Conversation Variables）→ 添加：
   | 名称 | 类型 | 默认值 |
   |------|------|--------|
   | `last_task_id` | string | 空 |
   | `last_report_id` | string | 空 |

2. 在核心流程里插入 **变量赋值** 节点（＋ → 变量赋值）：
   - 位置：`API成功判断 [是]` → **变量赋值** → `分析已启动`
   - 配置：目标变量 `last_task_id`，来源 `{{#调用分析API.body.task_id#}}`，方式 覆盖

> 对话变量在模板里引用为 `{{#conversation.last_task_id#}}`。

---

## 四、进阶：查询进度 / 查看报告 / 列出报告

### 4.1 查询进度路径
1. **条件分支** `有任务吗`：`{{#conversation.last_task_id#}}` 不为空
2. **HTTP** `查进度`：GET `{{#env.FASTAPI_BASE_URL#}}/api/v1/analyze/{{#conversation.last_task_id#}}`，头 `X-API-Key: {{#env.API_KEY#}}`
3. **条件分支** `分析完成吗`：`{{#查进度.body.status#}}` 等于 `completed`
   - [是] → **变量赋值** 存 `last_report_id = {{#查进度.body.report_id#}}` → **LLM** `格式化进度`
   - [否] → **LLM** `格式化进度`
4. **LLM** `格式化进度`：把 status/progress/report_id 转成友好中文

### 4.2 查看报告路径
1. **条件分支** `有报告吗`：`{{#conversation.last_report_id#}}` 不为空
2. **HTTP** `取报告`：GET `{{#env.FASTAPI_BASE_URL#}}/api/v1/reports/{{#conversation.last_report_id#}}`，头 `X-API-Key`
3. **LLM** `格式化报告`：把报告的 overview/action_items 转成摘要

### 4.3 列出报告路径
1. **HTTP** `列报告`：GET `{{#env.FASTAPI_BASE_URL#}}/api/v1/reports?page=1&page_size=5`，头 `X-API-Key`
2. **LLM** `格式化列表`：把返回的 items 转成报告列表

### 4.4 意图路由（把上面几条串起来）
加一个 **意图识别** LLM 节点（在开始后）：
- System：
  ```
  判断用户意图，输出 JSON：{"intent": "analyze | check_status | get_report | list_reports | unknown"}
  ```
- User：`{{#sys.query#}}`
- 结构化输出：`intent` 字段

然后加 4 个条件分支把 intent 路由到对应路径：
```
开始 → 意图识别 → [intent=analyze] 参数提取
意图识别 → [intent=check_status] 有任务吗
意图识别 → [intent=get_report] 有报告吗
意图识别 → [intent=list_reports] 列报告
意图识别 → [否则] 兜底回答（引导用户）
```

---

## 五、完整结构图（文字版）

```
开始 → 意图识别
  ├─[analyze]→ 参数提取 → URL检查 →[是]请补URL / [否]调用分析API → API成功判断
  │                                             [是]→ 变量赋值last_task_id → 分析已启动
  │                                             [否]→ 服务异常
  ├─[check_status]→ 有任务吗 →[是]查进度 → 分析完成吗 →[是]存report_id → 格式化进度
  │                                [否]兜底      [否]→ 格式化进度
  ├─[get_report]→ 有报告吗 →[是]取报告 → 格式化报告
  │                          [否]兜底
  ├─[list_reports]→ 列报告 → 格式化列表
  └─[unknown]→ 兜底回答
```

---

## 六、测试用例

| 输入 | 预期 |
|------|------|
| `分析 Figma 和 Canva` | 返回任务 ID + 竞品数 |
| `查询进度`（分析后 1 分钟） | 返回"正在采集/分析中" |
| `查询进度`（分析完成后） | 返回完成 + 报告 ID |
| `查看报告` | 返回报告摘要 |
| `列出报告` | 返回历史报告列表 |
| `今天天气怎么样` | 引导提示（unknown） |

---

## 七、常见问题

| 现象 | 原因 | 处理 |
|------|------|------|
| HTTP 节点 401 | API_KEY 环境变量没填/填错 | 检查 `{{#env.API_KEY#}}` 的值 = `.env` 里的 `API_AUTH_KEY` |
| HTTP 超时 | FASTAPI_BASE_URL 错误 | 必须 `http://competitor-radar-api:8000` |
| 结构化输出解析失败 | 模型不支持 / 没开开关 | 换 `deepseek-chat` 试；确认结构化输出开关打开 |
| 变量引用报"找不到" | 节点名/输出字段名对不上 | 用节点实际名称（中文名引用的要用中文） |
| 条件判断不生效 | 比较操作符/值类型不对 | intent 是字符串用"等于"；状态码数组用"包含" |
| 对话变量没记住 | 没加变量赋值节点 | 检查 last_task_id 赋值节点是否连在成功分支 |
