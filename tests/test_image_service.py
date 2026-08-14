"""报告图片本地化与图片服务接口的单元测试。

图片本地化：mock httpx 客户端，验证远程图片下载、URL 重写、失败保留原 URL。
图片服务接口：写临时文件验证正常访问与路径穿越防护。
"""

from __future__ import annotations

from unittest.mock import patch

import pytest


class _FakeStreamResponse:
    """模拟 httpx 流式响应（async context manager + aiter_bytes）。"""

    def __init__(self, url: str) -> None:
        self.ok = "bad" not in url
        self.status_code = 200 if self.ok else 404
        self.headers: dict = {}
        self._chunks = [b"\x89PNG\r\n\x1a\n"]  # 最小 PNG 文件头

    async def __aenter__(self) -> "_FakeStreamResponse":
        return self

    async def __aexit__(self, *args) -> bool:
        return False

    async def aiter_bytes(self):
        for chunk in self._chunks:
            yield chunk


class _FakeClient:
    """模拟 httpx.AsyncClient（async context manager + stream）。"""

    async def __aenter__(self) -> "_FakeClient":
        return self

    async def __aexit__(self, *args) -> bool:
        return False

    def stream(self, method: str, url: str) -> _FakeStreamResponse:
        return _FakeStreamResponse(url)


class TestLocalizeReportImages:
    @pytest.mark.asyncio
    async def test_localizes_remote_images(self, tmp_path, monkeypatch):
        """成功下载的远程图片被重写为本地接口路径，并写入本地文件。"""
        from app.services.image_service import localize_report_images

        monkeypatch.setattr("app.config.settings.reports_dir", str(tmp_path))

        md = "## 产品图\n![格力](https://storage.googleapis.com/bucket/a.png)\n"
        with patch("app.services.image_service.httpx.AsyncClient", return_value=_FakeClient()):
            result = await localize_report_images(md, "rep-123")

        assert "/api/v1/reports/rep-123/images/img-01.png" in result
        assert "https://storage.googleapis.com" not in result
        assert (tmp_path / "images" / "rep-123" / "img-01.png").exists()

    @pytest.mark.asyncio
    async def test_failed_download_keeps_original_url(self, tmp_path, monkeypatch):
        """下载失败的图片保留原 URL，不中断整篇报告。"""
        from app.services.image_service import localize_report_images

        monkeypatch.setattr("app.config.settings.reports_dir", str(tmp_path))

        md = "![好图](https://ok.example.com/a.png)\n![坏图](https://bad.example.com/b.jpg)\n"
        with patch("app.services.image_service.httpx.AsyncClient", return_value=_FakeClient()):
            result = await localize_report_images(md, "rep-456")

        assert "/api/v1/reports/rep-456/images/img-01.png" in result
        assert "https://bad.example.com/b.jpg" in result  # 失败图保留原 URL

    @pytest.mark.asyncio
    async def test_no_remote_images_unchanged(self, tmp_path, monkeypatch):
        """无远程图片时原样返回。"""
        from app.services.image_service import localize_report_images

        monkeypatch.setattr("app.config.settings.reports_dir", str(tmp_path))

        md = "纯文本，没有图片\n"
        result = await localize_report_images(md, "rep-789")
        assert result == md


class TestServeReportImage:
    @pytest.mark.asyncio
    async def test_serves_local_image(self, async_client, tmp_path, monkeypatch):
        """本地化图片可通过接口访问。"""
        monkeypatch.setattr("app.config.settings.reports_dir", str(tmp_path))
        img_dir = tmp_path / "images" / "rep-123"
        img_dir.mkdir(parents=True)
        (img_dir / "img-01.png").write_bytes(b"\x89PNG\r\n\x1a\n")

        resp = await async_client.get("/api/v1/reports/rep-123/images/img-01.png")
        assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_missing_image_returns_404(self, async_client, tmp_path, monkeypatch):
        """不存在的图片返回 404。"""
        monkeypatch.setattr("app.config.settings.reports_dir", str(tmp_path))
        resp = await async_client.get("/api/v1/reports/rep-123/images/img-99.png")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_path_traversal_blocked(self, async_client, tmp_path, monkeypatch):
        """路径穿越（如 ..）被拦截（Starlette 路由层 400 或接口守卫 404 均安全）。"""
        monkeypatch.setattr("app.config.settings.reports_dir", str(tmp_path))
        resp = await async_client.get("/api/v1/reports/rep-123/images/..")
        assert resp.status_code in (400, 404)
