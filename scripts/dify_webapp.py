#!/usr/bin/env python3
"""Dify WebApp 集成工具 — 通过 Dify 对话触发 CompetitorRadar 竞品分析。

用法:
    export DIFY_WEBAPP_TOKEN=app-xxx          # 或 --token 传入
    python scripts/dify_webapp.py "分析 Figma 和 Canva"

返回: Dify 助手的回复（通常是"竞品分析已启动 + 任务 ID"）。

注: 使用标准库 urllib（本环境 httpx 0.28 与 nginx 组合会 502）。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

# 自动加载项目 .env（含 DIFY_WEBAPP_TOKEN / DIFY_WEBAPP_BASE）
from dotenv import load_dotenv  # noqa: E402

load_dotenv()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="调用 Dify WebApp 对话接口触发竞品分析",
        epilog='示例: python scripts/dify_webapp.py "分析 Figma 和 Canva"',
    )
    parser.add_argument("query", help='对话内容，如 "分析 Figma 和 Canva"')
    parser.add_argument("--base", default=os.getenv("DIFY_WEBAPP_BASE", "http://localhost"), help="Dify 地址")
    parser.add_argument("--token", default=os.getenv("DIFY_WEBAPP_TOKEN", ""), help="WebApp API token（app- 开头）")
    parser.add_argument("--user", default="cli-user", help="用户名（用于会话隔离）")
    args = parser.parse_args()

    if not args.token:
        print(
            "错误: 未提供 WebApp token。\n"
            "  - 设置环境变量: export DIFY_WEBAPP_TOKEN=app-xxx\n"
            "  - 或加参数: --token app-xxx",
            file=sys.stderr,
        )
        sys.exit(1)

    url = f"{args.base.rstrip('/')}/v1/chat-messages"
    # ensure_ascii=True 把中文转义为 \uXXXX，避免 Windows 控制台/代理编码歧义
    payload = json.dumps(
        {"inputs": {}, "query": args.query, "response_mode": "blocking", "user": args.user},
        ensure_ascii=True,
    ).encode("utf-8")

    # 重试：DeepSeek 模型偶发断流（ChunkedEncodingError），重试常可恢复
    last_error: str | None = None
    text = ""
    for attempt in range(1, 4):
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Authorization": f"Bearer {args.token}",
                "Content-Type": "application/json; charset=utf-8",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                text = resp.read().decode("utf-8")
            break
        except urllib.error.HTTPError as exc:
            last_error = f"HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')[:300]}"
            if "ChunkedEncodingError" in last_error or "Response ended prematurely" in last_error:
                print(f"模型调用偶发中断，重试 {attempt}/3...", file=sys.stderr)
                continue
            print(last_error, file=sys.stderr)
            sys.exit(1)
        except Exception as exc:
            last_error = str(exc)
            print(f"调用失败，重试 {attempt}/3: {exc}", file=sys.stderr)
    else:
        print(f"重试后仍失败: {last_error}", file=sys.stderr)
        sys.exit(1)

    # 解析 SSE（blocking 模式返回 event/data 行）
    answer_parts: list[str] = []
    task_id = ""
    for line in text.splitlines():
        if not line.startswith("data: "):
            continue
        try:
            event = json.loads(line[6:])
        except json.JSONDecodeError:
            continue
        answer = event.get("answer", "")
        if answer:
            answer_parts.append(answer)
        if event.get("event") == "message" and event.get("task_id"):
            task_id = event.get("task_id", "")

    if answer_parts:
        print("\n".join(answer_parts))
    else:
        print("（Dify 未返回可显示的回复）")

    if task_id:
        print(f"\n[任务ID: {task_id}]")


if __name__ == "__main__":
    main()
