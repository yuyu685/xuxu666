# CompetitorRadar — Dify 知识库配置指南

本文档说明如何在 Dify 控制台中配置 CompetitorRadar 使用的 4 个知识库。

---

## 概览

| 知识库 | 用途 | 数据来源 | 更新频率 |
|--------|------|----------|----------|
| `industry_reports` | 行业报告和市场数据 | 第三方行业报告 PDF、Gartner/IDC 摘要 | 季度 |
| `competitor_profiles` | 竞品档案和历史分析 | CompetitorRadar 自动采集结果 | 每次分析 |
| `user_feedback` | 用户反馈和评价 | App Store/Google Play 评论、G2/Capterra | 每周 |
| `internal_docs` | 内部产品文档 | 产品 PRD、战略规划、会议纪要 | 按需 |

---

## 1. industry_reports（行业报告）

### 创建步骤

1. Dify 控制台 → **知识库** → **创建知识库**
2. 名称: `industry_reports`
3. 描述: `行业分析报告、市场规模数据、趋势预测`
4. 索引方式: **高质量模式**（保留原文，适合引用）
5. Embedding 模型: `text-embedding-3-small`（与 CompetitorRadar 一致）

### 上传内容建议

- 行业白皮书 PDF（Gartner 魔力象限、IDC MarketScape）
- SaaS 行业融资报告
- 年度趋势报告（如 State of SaaS、ProductBench）
- 竞品所在细分市场的分析文章（Markdown/TXT）

### Qdrant Payload 示例

```json
{
  "source": "industry_report",
  "title": "2024 SaaS 行业趋势报告",
  "author": "Gartner",
  "published_date": "2024-03",
  "topic": "SaaS 趋势",
  "content": "报告正文..."
}
```

---

## 2. competitor_profiles（竞品档案）

### 创建步骤

1. Dify 控制台 → **知识库** → **创建知识库**
2. 名称: `competitor_profiles`
3. 描述: `竞品公司档案、产品信息、定价、历史变更记录`
4. 索引方式: **高质量模式**

### 数据来源

**自动录入**（CompetitorRadar 每次分析后自动写入 Qdrant）：
```python
# collector_agent.py 中的 _upsert_to_qdrant 方法已完成
metadata = {
    "source": "competitor_profile",
    "competitor_name": "Notion",
    "url": "https://www.notion.so",
    "collected_at": "2024-08-01T12:00:00Z",
}
```

**手动补充**：
- 竞品融资新闻摘要
- 竞品创始人访谈记录
- 竞品定价变更历史

---

## 3. user_feedback（用户反馈）

### 创建步骤

1. Dify 控制台 → **知识库** → **创建知识库**
2. 名称: `user_feedback`
3. 描述: `应用商店评论、社区反馈、社交媒体评价`
4. 索引方式: **经济模式**（大量短文本，节省向量存储）

### 数据来源

- App Store 评论（通过 `app_review_scraper` 自动抓取）
- Google Play 评论
- G2 / Capterra / ProductHunt 用户评价
- Reddit / Twitter 竞品讨论帖

### Qdrant Payload 示例

```json
{
  "source": "user_feedback",
  "competitor_name": "Notion",
  "platform": "App Store",
  "rating": 4,
  "date": "2024-07-15",
  "content": "Great app but the mobile experience needs improvement..."
}
```

---

## 4. internal_docs（内部文档）

### 创建步骤

1. Dify 控制台 → **知识库** → **创建知识库**
2. 名称: `internal_docs`
3. 描述: `我方产品 PRD、战略文档、历史分析报告`
4. 索引方式: **高质量模式**

### 上传内容

- 产品 PRD（Markdown/PDF）
- 季度产品战略文档
- 用户研究报告
- 竞品分析的内部讨论记录

### Qdrant Payload 示例

```json
{
  "source": "internal_doc",
  "title": "Q3 产品战略 — AI 能力升级",
  "department": "Product",
  "date": "2024-07",
  "content": "文档正文..."
}
```

---

## Dify 控制台配置速查

| 配置项 | 推荐值 | 说明 |
|--------|--------|------|
| 分段最大长度 | 500 tokens | 竞品信息偏短文本 |
| 分段重叠 | 50 tokens | 保留上下文连贯 |
| 检索 top_k | 5 | 每次分析检索 5 条最相关 |
| 向量化模型 | text-embedding-3-small | 1536 维 |
| 检索策略 | 混合检索 (向量 + 关键词) | 提高召回率 |

---

## 验证

在 Dify 知识库页面使用**召回测试**功能验证：

```
# 测试 1 — 行业报告检索
query: "SaaS 市场 2024 趋势 AI 应用"
期望: 返回 industry_reports 中的相关片段

# 测试 2 — 竞品档案检索
query: "Notion 定价 免费版 限制"
期望: 返回 competitor_profiles 中 Notion 定价信息

# 测试 3 — 用户反馈检索
query: "Notion 用户抱怨 移动端 体验"
期望: 返回 user_feedback 中相关差评
```
