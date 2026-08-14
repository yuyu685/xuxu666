# =============================================================================
# CompetitorRadar — FastAPI 应用镜像
# =============================================================================
FROM python:3.12-slim

LABEL maintainer="CompetitorRadar Team"
LABEL description="CompetitorRadar AI-powered competitor analysis system"

# 环境变量
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# 系统依赖（weasyprint 需要 libpango 等）
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libffi-dev \
    libcairo2 \
    libgdk-pixbuf-xlib-2.0-0 \
    libgdk-pixbuf-2.0-0 \
    libpangocairo-1.0-0 \
    && rm -rf /var/lib/apt/lists/*

# 先装依赖（利用 Docker 缓存层）
COPY pyproject.toml .
RUN pip install --upgrade pip setuptools wheel \
    && pip install -e ".[dev]" \
    && pip install celery[redis]

# Playwright 浏览器独立层（与 pip 层分离，应用代码变化不会触发浏览器重装）
RUN playwright install --with-deps chromium

# 复制应用代码
COPY app/ ./app/
COPY alembic/ ./alembic/
COPY scripts/ ./scripts/
COPY dify/ ./dify/

# 创建报告输出目录
RUN mkdir -p /app/reports

EXPOSE 8000

# 默认启动命令（可被 docker-compose 覆盖）
# 注：单 worker —— 调度器与图 checkpoint（MemorySaver）均为进程内单实例，
# 多 worker 会导致状态串扰；生产如需多副本，请改为 PostgreSQL Checkpoint。
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
