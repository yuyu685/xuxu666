"""报告图片本地化 — 下载远程图片到本地，避免外链过期失效。

Firecrawl 等来源返回的截图 URL 带签名过期时间（约 2 周），报告引用后图片会失效。
本模块在报告生成时下载图片到本地存储（reports_data 卷），并把 Markdown 中的
远程 URL 重写为本地接口路径（/api/v1/reports/{report_id}/images/{filename}）。
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from urllib.parse import urlparse

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

# 匹配 Markdown 图片语法，仅捕获 http(s) 远程 URL
IMAGE_URL_RE = re.compile(r"!\[([^\]]*)\]\((https?://[^)\s]+)\)")

# 支持的图片扩展名；未知扩展名统一回退为 .jpg
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif"}


def _image_dir(report_id: str) -> Path:
    """返回某报告的图片存储目录。"""
    return Path(settings.reports_dir) / "images" / report_id


# 单张图片最大大小（防止超大响应打爆内存）
MAX_IMAGE_SIZE = 10 * 1024 * 1024  # 10MB


async def _download_image(url: str, dest: Path) -> bool:
    """流式下载单张图片到本地（带大小上限），失败不抛出。

    SSL 证书校验失败时降级为跳过校验重试一次（部分站点证书配置异常，
    如 CDN 主机名不匹配），保证报告图片能正常本地化。
    """
    import ssl

    for verify in (True, False):
        try:
            async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, verify=verify) as client:
                async with client.stream("GET", url) as resp:
                    if resp.status_code != 200:
                        logger.warning("Image download failed (%s): HTTP %s", url, resp.status_code)
                        return False
                    # 先看 Content-Length，超限直接跳过
                    content_length = resp.headers.get("content-length")
                    if content_length and int(content_length) > MAX_IMAGE_SIZE:
                        logger.warning("Image too large (%s bytes), skipped: %s", content_length, url)
                        return False
                    # 流式读取，累计超限即中止
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in resp.aiter_bytes():
                        total += len(chunk)
                        if total > MAX_IMAGE_SIZE:
                            logger.warning("Image exceeded %d bytes, skipped: %s", MAX_IMAGE_SIZE, url)
                            return False
                        chunks.append(chunk)
                    data = b"".join(chunks)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(data)
                    return True
        except ssl.SSLError as exc:
            if verify:
                logger.warning(
                    "Image SSL verify failed (%s), retrying without verify: %s",
                    url, exc,
                )
                continue
            logger.warning("Image download failed even without SSL verify (%s): %s", url, exc)
            return False
        except Exception as exc:
            logger.warning("Image download failed (%s): %s", url, exc)
            return False
    return False


async def localize_report_images(markdown: str, report_id: str) -> str:
    """下载 Markdown 中的远程图片并重写为本地路径。

    Args:
        markdown: 原始 Markdown（可能含远程图片 URL）。
        report_id: 报告 ID（用于组织图片目录与生成接口路径）。

    Returns:
        str: 重写后的 Markdown；下载失败的图片保留原 URL。
    """
    matches = list(IMAGE_URL_RE.finditer(markdown))
    if not matches:
        return markdown

    # 逐张下载并记录替换区间（从后往前不适用，用反向收集后整体重组）
    replacements: list[tuple[int, int, str]] = []
    for i, m in enumerate(matches, start=1):
        alt, url = m.group(1), m.group(2)

        ext = Path(urlparse(url).path).suffix.lower()
        if ext not in _IMAGE_EXTS:
            ext = ".jpg"
        fname = f"img-{i:02d}{ext}"
        dest = _image_dir(report_id) / fname

        if await _download_image(url, dest):
            local_url = f"/api/v1/reports/{report_id}/images/{fname}"
            replacements.append((m.start(0), m.end(0), f"![{alt}]({local_url})"))
            logger.info("Image localized: %s → %s", url, local_url)

    if not replacements:
        return markdown

    # 按原始顺序重组 Markdown
    parts: list[str] = []
    cursor = 0
    for start, end, new in replacements:
        parts.append(markdown[cursor:start])
        parts.append(new)
        cursor = end
    parts.append(markdown[cursor:])
    return "".join(parts)
