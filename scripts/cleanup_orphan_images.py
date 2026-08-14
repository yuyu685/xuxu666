#!/usr/bin/env python3
"""报告图片巡检清理（R4.2）— 删除孤儿图片目录，统计失效引用。

报告删除后，其本地化图片目录（reports/images/<report_id>/）可能残留。
本脚本：
1. 对比数据库中的报告 ID 与磁盘上的图片目录，删除孤儿目录
2. 扫描报告中引用的本地图片，报告失效引用数量

用法（容器内）:
    python scripts/cleanup_orphan_images.py            # 仅扫描
    python scripts/cleanup_orphan_images.py --delete   # 删除孤儿目录
"""

from __future__ import annotations

import asyncio
import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")

IMAGES_DIR = Path(__file__).resolve().parent.parent / "reports" / "images"


async def get_report_ids() -> set[str]:
    """从数据库读取所有报告 ID。"""
    from app.database import async_session_factory
    from app.models.report import Report
    from sqlalchemy import select

    async with async_session_factory() as session:
        result = await session.execute(select(Report.id))
        return {str(r[0]) for r in result.all()}


async def get_report_contents() -> list[tuple[str, str]]:
    """读取所有报告的 ID 与内容（用于失效引用检查）。"""
    from app.database import async_session_factory
    from app.models.report import Report
    from sqlalchemy import select

    async with async_session_factory() as session:
        result = await session.execute(select(Report.id, Report.content))
        return [(str(r[0]), r[1] or "") for r in result.all()]


def main() -> None:
    delete = "--delete" in sys.argv

    if not IMAGES_DIR.exists():
        print(f"图片目录不存在: {IMAGES_DIR}")
        return

    report_ids = asyncio.run(get_report_ids())
    image_dirs = [d for d in IMAGES_DIR.iterdir() if d.is_dir()]

    orphaned = [d for d in image_dirs if d.name not in report_ids]
    print(f"图片目录: {len(image_dirs)} 个 | 数据库报告: {len(report_ids)} 个 | 孤儿目录: {len(orphaned)} 个")

    for d in orphaned:
        size = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
        print(f"  孤儿: {d.name} ({size//1024} KB)")
        if delete:
            import shutil

            shutil.rmtree(d)
            print(f"    → 已删除")

    # 失效引用检查：报告内容引用了不存在的本地图片
    broken = 0
    existing_files = {
        str(p.relative_to(IMAGES_DIR)) for p in IMAGES_DIR.rglob("*") if p.is_file()
    }
    for rid, content in asyncio.run(get_report_contents()):
        refs = re.findall(r"/api/v1/reports/[0-9a-f-]+/images/([^)#\s]+)", content)
        for ref in refs:
            if ref not in existing_files:
                broken += 1
    print(f"报告中失效的本地图片引用: {broken} 个")

    if delete:
        print("清理完成" if orphaned or broken else "无需清理")
    else:
        print("（未删除；加 --delete 实际清理）")


if __name__ == "__main__":
    main()
