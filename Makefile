SHELL := /bin/bash

.PHONY: help check clean clean-dist build_basic build_basic_no_upload package-noencrypt upload install-local reinstall-local

UV ?= uv
UV_CACHE_DIR ?= /private/tmp/query-bridge-engine-uv-cache
DIST_DIR ?= dist
TWINE_REPOSITORY ?= nexus
PIP ?= $(UV) --cache-dir "$(UV_CACHE_DIR)" run python -m pip
PIP_INSTALL_FLAGS ?= --force-reinstall --no-deps

help:
	@echo "可用命令:"
	@echo "  make check                 运行 ruff 和 pytest"
	@echo "  make build_basic_no_upload 构建 whl/sdist，不上传"
	@echo "  make build_basic           构建 whl/sdist，并上传到 twine 仓库"
	@echo "  make package-noencrypt     build_basic_no_upload 的别名"
	@echo "  make upload                上传 dist 中最新 whl 到仓库，默认 TWINE_REPOSITORY=nexus"
	@echo "  make install-local         pip 安装 dist 中最新 whl"
	@echo "  make reinstall-local       重新构建并本地 pip 安装"
	@echo "  make clean                 清理构建、测试和缓存产物"

check:
	@set -euo pipefail; \
	$(UV) --cache-dir "$(UV_CACHE_DIR)" run ruff check .; \
	$(UV) --cache-dir "$(UV_CACHE_DIR)" run pytest

clean-dist:
	@set -euo pipefail; \
	rm -rf "$(DIST_DIR)" build; \
	rm -rf *.egg-info src/*.egg-info

clean: clean-dist
	@set -euo pipefail; \
	rm -rf .pytest_cache .ruff_cache; \
	find . -type d -name __pycache__ -prune -exec rm -rf {} +; \
	find . -type f -name '*.py[co]' -delete

build_basic_no_upload: clean-dist check
	@set -euo pipefail; \
	echo "开始构建 query-bridge-engine wheel 和 sdist"; \
	$(UV) --cache-dir "$(UV_CACHE_DIR)" build --out-dir "$(DIST_DIR)"; \
	WHL_FILE="$$(ls -t "$(DIST_DIR)"/*.whl 2>/dev/null | head -n 1 || true)"; \
	SDIST_FILE="$$(ls -t "$(DIST_DIR)"/*.tar.gz 2>/dev/null | head -n 1 || true)"; \
	if [ -z "$$WHL_FILE" ]; then \
		echo "错误: 未找到 whl 文件" >&2; \
		exit 1; \
	fi; \
	$(UV) --cache-dir "$(UV_CACHE_DIR)" run twine check "$(DIST_DIR)"/*; \
	echo "构建完成:"; \
	echo "  wheel: $$WHL_FILE"; \
	if [ -n "$$SDIST_FILE" ]; then \
		echo "  sdist: $$SDIST_FILE"; \
	fi; \
	echo "后端可通过以下命令安装:"; \
	echo "  pip install $$WHL_FILE"

package-noencrypt: build_basic_no_upload

build_basic: build_basic_no_upload upload

upload:
	@set -euo pipefail; \
	WHL_FILE="$$(ls -t "$(DIST_DIR)"/*.whl 2>/dev/null | head -n 1 || true)"; \
	if [ -z "$$WHL_FILE" ]; then \
		echo "错误: 未找到 whl 文件，请先执行 make build_basic_no_upload" >&2; \
		exit 1; \
	fi; \
	echo "正在上传 wheel 到 twine 仓库: $(TWINE_REPOSITORY)"; \
	echo "  文件: $$WHL_FILE"; \
	$(UV) --cache-dir "$(UV_CACHE_DIR)" run twine upload -r "$(TWINE_REPOSITORY)" "$$WHL_FILE"; \
	echo "上传成功"

install-local:
	@set -euo pipefail; \
	WHL_FILE="$$(ls -t "$(DIST_DIR)"/*.whl 2>/dev/null | head -n 1 || true)"; \
	if [ -z "$$WHL_FILE" ]; then \
		echo "错误: 未找到 whl 文件，请先执行 make build_basic_no_upload" >&2; \
		exit 1; \
	fi; \
	echo "正在通过 pip 安装本地 wheel: $$WHL_FILE"; \
	$(PIP) install $(PIP_INSTALL_FLAGS) "$$WHL_FILE"

reinstall-local: build_basic_no_upload install-local
