# =============================================================================
# CompetitorRadar — 常用命令
# =============================================================================
.PHONY: help up down logs restart status clean migrate seed demo test lint format

# 默认目标：显示帮助
help:
	@echo "CompetitorRadar — 可用命令:"
	@echo ""
	@echo "  环境管理"
	@echo "  make up              启动所有服务 (docker compose up -d)"
	@echo "  make down            停止所有服务"
	@echo "  make restart         重启所有服务"
	@echo "  make status          查看服务状态"
	@echo "  make logs            查看所有服务日志"
	@echo "  make logs APP=fastapi-app  查看指定服务日志"
	@echo ""
	@echo "  开发环境"
	@echo "  make install         安装 Python 依赖 (本地开发)"
	@echo "  make install-dev     安装开发依赖"
	@echo "  make dev             本地启动 FastAPI (uvicorn --reload)"
	@echo ""
	@echo "  数据库"
	@echo "  make migrate         运行数据库迁移 (alembic upgrade head)"
	@echo "  make migration MSG='desc'  生成新迁移文件"
	@echo "  make seed            导入行业知识库种子数据"
	@echo ""
	@echo "  测试 & 代码质量"
	@echo "  make test            运行单元测试"
	@echo "  make test-cov        运行测试 + 覆盖率报告"
	@echo "  make lint            代码检查 (ruff + mypy)"
	@echo "  make format          代码格式化 (ruff format)"
	@echo ""
	@echo "  演示"
	@echo "  make demo            运行分析演示脚本"
	@echo ""
	@echo "  清理"
	@echo "  make clean           删除临时文件"
	@echo "  make clean-all       删除所有 Docker 数据卷 (⚠ 不可逆)"

# ---------------------------------------------------------------------------
# Docker 环境管理
# ---------------------------------------------------------------------------
up:
	docker compose up -d
	@echo "✅ 所有服务已启动"
	@docker compose ps

down:
	docker compose down
	@echo "✅ 所有服务已停止"

restart:
	docker compose restart
	@echo "✅ 所有服务已重启"

status:
	docker compose ps

logs:
	@if [ -z "$(APP)" ]; then \
		docker compose logs -f --tail=100; \
	else \
		docker compose logs -f --tail=100 $(APP); \
	fi

# ---------------------------------------------------------------------------
# 本地开发
# ---------------------------------------------------------------------------
install:
	pip install -e .

install-dev:
	pip install -e ".[dev]"
	pre-commit install

dev:
	uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload --log-level debug

# ---------------------------------------------------------------------------
# 数据库
# ---------------------------------------------------------------------------
migrate:
	cd alembic && alembic upgrade head
	@echo "✅ 数据库迁移完成"

migration:
	@if [ -z "$(MSG)" ]; then \
		echo "用法: make migration MSG='描述你的变更'"; \
		exit 1; \
	fi
	cd alembic && alembic revision --autogenerate -m "$(MSG)"
	@echo "✅ 迁移文件已生成"

seed:
	python scripts/seed_knowledge.py
	@echo "✅ 知识库种子数据导入完成"

# ---------------------------------------------------------------------------
# 演示
# ---------------------------------------------------------------------------
demo:
	python scripts/run_analysis_demo.py

# ---------------------------------------------------------------------------
# 测试 & 代码质量
# ---------------------------------------------------------------------------
test:
	pytest tests/ -v --tb=short

test-cov:
	pytest tests/ -v --tb=short --cov=app --cov-report=html --cov-report=term

lint:
	ruff check app/ tests/ scripts/
	mypy app/ --ignore-missing-imports
	@echo "✅ Lint 通过"

format:
	ruff format app/ tests/ scripts/
	ruff check --fix app/ tests/ scripts/
	@echo "✅ 格式化完成"

# ---------------------------------------------------------------------------
# 清理
# ---------------------------------------------------------------------------
clean:
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".mypy_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".ruff_cache" -exec rm -rf {} + 2>/dev/null || true
	rm -rf htmlcov/ reports/*.pdf 2>/dev/null || true
	@echo "✅ 临时文件已清理"

clean-all: down
	docker compose down -v
	rm -rf reports/* 2>/dev/null || true
	@echo "⚠ 所有数据卷和容器已删除"
