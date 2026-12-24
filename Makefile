# Makefile for EduMatcher project
# Structure: timestamp-file dependencies for smart re-runs; each command target
# may depend on one or more stamp files that track when a task last succeeded.

.PHONY: help install reinstall clean-venv test test-e2e mutate forensics test-container test-short test-html verify \
check _check lint format typecheck pre-commit \
build clean maintainer-clean docs docs-serve web-site web-site-serve web-site-upload run pull-all \
black flake8 mypy msgen-check msgen dbdocs dbdocs-check openapi openapi-check completion \
mcp-check mcp-catalog-check

# Makefile itself as a dependency to ensure re-evaluation when changed.
# NOTE: Requires GNU Make 4.3+. macOS ships with 3.81 (brew install make to upgrade).
.EXTRA_PREREQS := $(firstword $(MAKEFILE_LIST))

.DEFAULT_GOAL := help

SHELL := $(shell which bash)

.DELETE_ON_ERROR:
.ONESHELL:

# ============================================================================================
# Colors & formatting
# ============================================================================================
BLACK_COLOR  := \033[0;30m
RED          := \033[0;31m
GREEN        := \033[0;32m
DARKYELLOW   := \033[0;33m
BLUE         := \033[0;34m
YELLOW       := \033[1;33m
BRIGHTCYAN   := \033[1;36m
NC           := \033[0m

# ============================================================================================
# Tool availability
# ============================================================================================
POETRY := $(shell command -v poetry 2>/dev/null)
ifeq ($(POETRY),)
    $(error poetry not found. Install with: pip install poetry)
endif

# ============================================================================================
# Variables
# ============================================================================================
SRC_DIR   := src
TEST_DIR  := tests
DOCS_DIR  := docs
DIST_DIR  := dist
BUILD_DIR := .build

PROJECT   := edumatcher
APP_NAME  := EduMatcher
VERSION   := $(shell grep '^version' pyproject.toml | head -1 | cut -d'"' -f2)
PYPI_NAME := $(PROJECT)

COVERAGE := 85

SRC_FILES  := $(shell find $(SRC_DIR) -name '*.py')
TEST_FILES := $(shell find $(TEST_DIR) -name '*.py')
SPEC_DIR   := spec
SPEC_FILES := $(shell find $(SPEC_DIR) -name '*.yaml' 2>/dev/null)
MISC_FILES := pyproject.toml README.md
LOCK_FILE  := poetry.lock

# Stamp files — touch these to record a successful run
STAMP_DIR         := .makefile-stamps
$(shell mkdir -p $(STAMP_DIR))

INSTALL_STAMP   := $(STAMP_DIR)/install-stamp
FORMAT_STAMP    := $(STAMP_DIR)/format-stamp
LINT_STAMP      := $(STAMP_DIR)/lint-stamp
PYRIGHT_STAMP   := $(STAMP_DIR)/pyright-stamp
TYPECHECK_STAMP := $(STAMP_DIR)/typecheck-stamp
TEST_STAMP      := $(STAMP_DIR)/test-stamp
MSGEN_STAMP     := $(STAMP_DIR)/msgen-stamp

PYPI_VERSION := $(shell echo $(VERSION) | tr -d '-')
BUILD_WHEEL  := $(DIST_DIR)/$(PYPI_NAME)-$(PYPI_VERSION)-py3-none-any.whl
BUILD_SDIST  := $(DIST_DIR)/$(PYPI_NAME)-$(PYPI_VERSION).tar.gz

UNAME_S := $(shell uname -s)
ifeq ($(UNAME_S),Darwin)
    PUPPETEER_EXECUTABLE_PATH ?= /Applications/Google Chrome.app/Contents/MacOS/Google Chrome
else
    PUPPETEER_EXECUTABLE_PATH ?= /usr/bin/google-chrome
endif

# ============================================================================================
# Timestamp dependencies
# ============================================================================================

# Install dependencies if pyproject.toml or poetry.lock changed
# The lockfile dependency will createthe initial ".venv/" directory
# 	@poetry config virtualenvs.in-project true --local
#	@poetry env remove --all
#	@rm -rf .venv

$(INSTALL_STAMP): pyproject.toml $(LOCK_FILE) build-tools/package.json
	@echo -e "$(DARKYELLOW)- Installing python dependencies...$(NC)"
	@poetry install --with dev,docs
	# Check if .venv/bin/activate exists
	@if [ ! -f .venv/bin/activate ]; then \
		echo -e "$(RED)✗ Virtual environment not created. Check poetry installation.$(NC)"; \
		exit 1; \
	fi
	source .venv/bin/activate
	@echo -e "$(GREEN)✓ Project python dependencies installed$(NC)"
	@echo -e "$(DARKYELLOW)- Installing node build-tools for documentation...$(NC)"
# First check if PUPPETEER_EXECUTABLE_PATH target does exist
	@if [ ! -f "$(PUPPETEER_EXECUTABLE_PATH)" ]; then \
		echo -e "$(RED)✗ Puppeteer executable not found at $(PUPPETEER_EXECUTABLE_PATH). Install Google Chrome or set PUPPETEER_EXECUTABLE_PATH correctly.$(NC)"; \
		exit 1; \
	fi
# If lock-file exists run "npm ci" to install node build-tools dependencies
# and if it doesn't exist, run "npm install" to create it
# We use skip download for Puppeteer to avoid unnecessary downloads since
# PUPPETEER_EXECUTABLE_PATH points to the correct Chrome executable
	@if [ -f build-tools/package-lock.json ]; then \
		PUPPETEER_SKIP_DOWNLOAD=1 npm ci --prefix build-tools; \
	else \
		PUPPETEER_SKIP_DOWNLOAD=1 npm install --prefix build-tools; \
	fi
	@echo -e "$(GREEN)✓ Node build-tools for documentation installed$(NC)"
	@touch $(INSTALL_STAMP)
	

$(LOCK_FILE): pyproject.toml
	@echo -e "$(DARKYELLOW)- Regenerating lock file...$(NC)"
	@poetry lock
	@touch $(LOCK_FILE)

$(FORMAT_STAMP): $(SRC_FILES) $(TEST_FILES)
	@echo -e "$(DARKYELLOW)- Running code formatter (black --check)...$(NC)"
	@if poetry run black --check $(SRC_DIR) $(TEST_DIR) -q; then \
		touch $(FORMAT_STAMP); \
		echo -e "$(GREEN)✓ Formatting check passed$(NC)"; \
	else \
		rm -f $(FORMAT_STAMP); \
		echo -e "$(RED)✗ Black formatting check failed. Run 'poetry run black $(SRC_DIR) $(TEST_DIR)' to fix.$(NC)"; \
		exit 1; \
	fi

$(LINT_STAMP): $(SRC_FILES) $(TEST_FILES)
	@echo -e "$(DARKYELLOW)- Running linter (flake8)...$(NC)"
	@if poetry run flake8 $(SRC_DIR) $(TEST_DIR); then \
		touch $(LINT_STAMP); \
		echo -e "$(GREEN)✓ Flake8 linting passed$(NC)"; \
	else \
		echo -e "$(RED)✗ Flake8 linting failed$(NC)"; \
		exit 1; \
	fi

$(MSGEN_STAMP): $(SPEC_FILES) $(SRC_FILES)
	@echo -e "$(DARKYELLOW)- Checking generated messages match the spec (pm-msgen)...$(NC)"
	@if poetry run pm-msgen check; then \
		touch $(MSGEN_STAMP); \
		echo -e "$(GREEN)✓ Generated messages match $(SPEC_DIR)/$(NC)"; \
	else \
		rm -f $(MSGEN_STAMP); \
		echo -e "$(RED)✗ Generated message bindings are out of date. Run 'make msgen' (or 'poetry run pm-msgen generate') and commit the result.$(NC)"; \
		exit 1; \
	fi

$(PYRIGHT_STAMP): $(SRC_FILES) $(TEST_FILES)
	@if poetry run pyright --version >/dev/null 2>&1; then \
		echo -e "$(DARKYELLOW)- Running pyright...$(NC)"; \
		if poetry run pyright --level error $(SRC_DIR) $(TEST_DIR); then \
			echo -e "$(GREEN)✓ Pyright passed$(NC)"; \
		else \
			echo -e "$(RED)✗ Pyright failed$(NC)"; \
			exit 1; \
		fi; \
	else \
		echo -e "$(YELLOW)⚠  pyright not found, skipping (install with: poetry add --group dev pyright)$(NC)"; \
	fi
	@touch $(PYRIGHT_STAMP)

$(TYPECHECK_STAMP): $(SRC_FILES) $(TEST_FILES)
	@echo -e "$(DARKYELLOW)- Running type checker (mypy)...$(NC)"
	@if poetry run mypy $(SRC_DIR) $(TEST_DIR); then \
		touch $(TYPECHECK_STAMP); \
		echo -e "$(GREEN)✓ Mypy type checking passed$(NC)"; \
	else \
		echo -e "$(RED)✗ Mypy type checking failed$(NC)"; \
		exit 1; \
	fi

$(TEST_STAMP): $(SRC_FILES) $(TEST_FILES)
	@echo -e "$(DARKYELLOW)- Running tests with coverage check (≥$(COVERAGE)%)...$(NC)"
	@if poetry run pytest -n logical tests \
		--cov=$(SRC_DIR)/$(PROJECT) \
		--cov-report=term-missing \
		--cov-report=xml \
		--cov-fail-under=$(COVERAGE) \
		-q; then \
		touch $(TEST_STAMP); \
		echo -e "$(GREEN)✓ All tests passed with required coverage$(NC)"; \
	else \
		echo -e "$(RED)✗ Tests failed or coverage below $(COVERAGE)%$(NC)"; \
		exit 1; \
	fi

$(BUILD_WHEEL) $(BUILD_SDIST): $(SRC_FILES) $(MISC_FILES)
	@echo -e "$(DARKYELLOW)- Building packages...$(NC)"
	@if poetry build; then \
		echo -e "$(GREEN)✓ Packages built$(NC)"; \
	else \
		echo -e "$(RED)✗ Package build failed$(NC)"; \
		exit 1; \
	fi
	@echo -e "$(DARKYELLOW)- Verifying packages with twine...$(NC)"
	@if poetry run twine check dist/*.whl dist/*.tar.gz; then \
		echo -e "$(GREEN)✓ 📦 Package verification passed$(NC)"; \
	else \
		echo -e "$(RED)✗ Package verification failed$(NC)"; \
		exit 1; \
	fi

# ============================================================================================
# Help
# ============================================================================================
define print_section
	@echo ""
	@echo -e "$(BRIGHTCYAN)$1:$(NC)"
	@grep -E '^($(2)):.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  $(BLUE)%-22s$(NC) %s\n", $$1, $$2}' | sort
endef

help: ## Show this help message
	@echo -e "$(DARKYELLOW)EduMatcher — Makefile targets$(NC)"
	$(call print_section,Project Setup,install|reinstall|run)
	$(call print_section,Code Quality,check|lint|format|typecheck|pre-commit|dbdocs-check|openapi-check)
	$(call print_section,Testing,test|test-short|test-html|verify)
	$(call print_section,Build & Documentation,build|docs|docs-serve|dbdocs|openapi)
	$(call print_section,Web Site,web-site|web-site-serve|web-site-upload)
	$(call print_section,Cleanup,clean|clean-venv|maintainer-clean)
	$(call print_section,Git Operations,pull-all)
	@echo ""

# ============================================================================================
# Development environment
# ============================================================================================
install: $(INSTALL_STAMP) ## Install project dependencies into .venv
	@:

info-venv: ## List the current virtual environment path
	@poetry env info --path

list-venv: ## List all virtual environments managed by poetry
	@poetry env list --full-path

rm-venv: ## Remove all current virtual environment managed by poetry
	@poetry env remove --all
	@rm -rf .venv
	@echo -e "$(GREEN)✓ All virtual environments removed$(NC)"

reinstall: clean-venv install ## Remove .venv and reinstall from scratch
	@echo -e "$(GREEN)✓ Project reinstalled$(NC)"

run: ## Launch the full system (engine + all processes) via launch_all.sh
	@bash launch_all.sh

# ============================================================================================
# Testing
# ============================================================================================
test: $(TEST_STAMP) ## Run test suite (excl. perf), terminal coverage report [stamp-cached]
	@:

test-perf: ## Run performance tests (marked with @pytest.mark.perf)
	@echo -e "$(DARKYELLOW)- Running performance tests...$(NC)"
	@poetry run pytest -o addopts='' tests -v -s -m perf -p no:cov

mutate: ## Mutation testing of the matching engine: every mutant x full suite (~50 min); selections: tools/mutate_engine.py --help
	@echo -e "$(DARKYELLOW)- Running matching-engine mutation tests (tools/mutate_engine.py)...$(NC)"
	@poetry run python tools/mutate_engine.py

sim-forensics: ## Running SIM forensics from default SIM data and output directories
	@$(MAKE) forensics DATA="${HOME}/.edumatcher-sim/data/" OUT="${HOME}/.edumatcher-sim/forensics/" SLOW="1"

forensics: ## Check a stopped sim run's records against each other: make forensics DATA=<data dir> OUT=<report dir> [SLOW=1]
	@if [ -z "$(DATA)" ] || [ -z "$(OUT)" ]; then \
		echo -e "$(RED)✗ usage: make forensics DATA=<data dir> OUT=<report dir>$(NC)"; exit 1; \
	fi
	@poetry run pm-sim-forensics --data "$(DATA)" --out "$(OUT)" $(if $(SLOW),--slow); \
	rc=$$?; if [ $$rc -eq 1 ]; then \
		echo -e "$(DARKYELLOW)! some checks FAILed or hit an ERROR: that is the finding, see the report$(NC)"; \
	elif [ $$rc -ne 0 ]; then exit $$rc; fi

test-e2e: ## End-to-end tests on a real exchange: mini profile, trader, pm-monitor, dash bridge (fixed ports)
	@echo -e "$(DARKYELLOW)- Running end-to-end tests (needs the exchange ports free and dash-gui npm install)...$(NC)"
	@poetry run pytest -o addopts='' tests -v -m e2e -p no:cov

# The container stack end to end (WP-E3): builds the images from this
# checkout (NOBUILD=1 skips that), then deployment/docker's make up-all. Takes
# E3_SOAK_MIN (30) minutes and more; needs no EduMatcher stack running and an
# empty deployment/docker/data.
test-container: ## End-to-end tests on the container stack: make up-all, failures, a soak (E3_SOAK_MIN=30)
	@echo -e "$(DARKYELLOW)- Running container end-to-end tests (builds the images; E3_SOAK_MIN=$${E3_SOAK_MIN:-30} min soak)...$(NC)"
	@env_file=deployment/docker/.env; had_env=0; [ -f "$$env_file" ] && had_env=1; \
	status=0; \
	{ [ "$(NOBUILD)" = "1" ] || { $(MAKE) -C deployment/docker build && $(MAKE) -C deployment/docker build-guis; }; } \
		&& poetry run pytest -o addopts='' tests/test_container_e2e.py -v -s -m container -p no:cov \
		|| status=$$?; \
	[ "$$had_env" = 1 ] || rm -f "$$env_file"; \
	exit $$status

test-short: ## Run tests quickly with no coverage output
	@echo -e "$(DARKYELLOW)- Running short test run (no coverage)...$(NC)"
	@poetry run pytest tests/ -q --no-cov

test-html: ## Run tests, generate HTML + XML coverage reports
	@echo -e "$(DARKYELLOW)- Running tests with HTML coverage...$(NC)"
	@poetry run pytest tests/ \
		--cov=$(SRC_DIR)/$(PROJECT) \
		--cov-report=html \
		--cov-report=xml \
		--cov-fail-under=$(COVERAGE) \
		-q
	@echo -e "$(GREEN)✓ Reports: htmlcov/index.html and coverage.xml$(NC)"

test-malloc: ## Run tests with memory allocation tracking (requires pytest-malloc)
	@echo -e "$(DARKYELLOW)- Running tests with PYTHONTRACEMALLOC ...$(NC)"
	@PYTHONTRACEMALLOC=1 poetry run pytest -n logical -W error::ResourceWarning -x

verify: ## Run end-to-end deterministic matching verification suite
	@if [ ! -f tools/verify_matching.sh ]; then \
		echo -e "$(RED)✗ tools/verify_matching.sh not found$(NC)"; exit 1; \
	fi
	@bash tools/verify_matching.sh

stress-test: ## Run stress tests for the system
	@echo -e "$(DARKYELLOW)- Running stress tests, this may take a while...$(NC)"
	@for i in 1 2 3 4 5; do \
		echo -e "$(DARKYELLOW)  - Stress test iteration $$i...$(NC)"; \
		poetry run pytest -n logical tests \
	    -q --no-cov -p no:randomly -rf 2>&1 | grep -E "^FAILED|passed|failed" | tail -3; \
		if [ $$? -ne 0 ]; then \
			echo -e "$(RED)✗ Stress tests failed$(NC)"; exit 1; \
		fi; \
	done
	echo -e "$(GREEN)✓ Stress test completed$(NC)"; 

# ============================================================================================
# Code quality
# ============================================================================================
check: ## Run all code quality checks in parallel (format + lint + typecheck)
	$(MAKE) -j 6 _check

_check: format lint typecheck typecheck-pyright msgen-check dbdocs-check openapi-check mcp-catalog-check ## Run all code quality checks (format + lint + typecheck + generated docs)
	@:

lint flake8: $(LINT_STAMP) ## Run flake8 linting [stamp-cached]
	@:

format black: $(FORMAT_STAMP) ## Check formatting with black [stamp-cached]
	@:

typecheck mypy: $(TYPECHECK_STAMP) ## Run mypy type checking [stamp-cached]
	@:

typecheck-pyright: $(PYRIGHT_STAMP) ## Run pyright type checking [stamp-cached]
	@:

msgen-check: $(MSGEN_STAMP) ## Verify generated message bindings match spec/ [stamp-cached]
	@:

msgen: ## Regenerate message bindings from spec/ (run after editing a spec file)
	@echo -e "$(DARKYELLOW)- Regenerating message bindings from $(SPEC_DIR)/...$(NC)"
	@poetry run pm-msgen generate
	@touch $(MSGEN_STAMP)
	@echo -e "$(GREEN)✓ Generated message bindings are up to date$(NC)"

dbdocs: ## Regenerate the architecture book's SQLite schema reference
	@PYTHONPATH=$(SRC_DIR) poetry run python -m edumatcher.sqlite_schema_docs generate

dbdocs-check: ## Verify the generated SQLite schema reference matches runtime schemas
	@PYTHONPATH=$(SRC_DIR) poetry run python -m edumatcher.sqlite_schema_docs check

openapi: ## Regenerate the committed REST contract spec/rest/openapi.json (after a deliberate API change)
	@PYTHONPATH=$(SRC_DIR) poetry run python -m edumatcher.api_gateway.contract generate
	@poetry run python $(MCP_DIR)/scripts/sync_catalog.py

openapi-check: ## Verify spec/rest/openapi.json matches what pm-api-gwy publishes
	@PYTHONPATH=$(SRC_DIR) poetry run python -m edumatcher.api_gateway.contract check

# The MCP server (mcp/) is a separate package with its own virtualenv. Its
# endpoint catalogue is generated from spec/rest/openapi.json (`make openapi`
# regenerates both); the drift check needs only the standard library.
MCP_DIR    := mcp
MCP_PYTHON ?= python3.14
MCP_STAMP  := $(MCP_DIR)/.venv/.installed

mcp-catalog-check: ## Verify mcp/'s endpoint catalogue matches spec/rest/openapi.json
	@poetry run python $(MCP_DIR)/scripts/sync_catalog.py --check

$(MCP_STAMP): $(MCP_DIR)/pyproject.toml
	$(MCP_PYTHON) -m venv $(MCP_DIR)/.venv
	$(MCP_DIR)/.venv/bin/pip install -q -e $(MCP_DIR) --group $(MCP_DIR)/pyproject.toml:dev
	@touch $@

mcp-check: $(MCP_STAMP) ## Check the MCP server package: tests, catalogue, mypy, pyright, black, flake8
	set -e  # .ONESHELL: without it only the last line's status counts
	cd $(MCP_DIR)
	.venv/bin/pytest -q -p no:cacheprovider
	.venv/bin/python scripts/sync_catalog.py --check
	.venv/bin/mypy src tests scripts
	.venv/bin/pyright src tests
	.venv/bin/black --check src tests scripts
	.venv/bin/flake8 --config ../.flake8 src tests scripts

completion: ## Regenerate bash/zsh completion scripts for every pm-* command
	@poetry run python tools/gen_completion.py

pre-commit: $(INSTALL_STAMP) ## Run all quality checks + short test (pre-commit gate)
	@echo -e "$(DARKYELLOW)Running pre-commit checks...$(NC)"
	@$(MAKE) -j 4 _check
	@$(MAKE) test-short
	@echo -e "$(GREEN)✓ All pre-commit checks passed$(NC)"

# ============================================================================================
# Build
# ============================================================================================
build: $(INSTALL_STAMP) check test docs $(BUILD_WHEEL) $(BUILD_SDIST) ## Build sdist + wheel (runs check, test, docs first)
	@:

mp-build: ## Build wheel and install into the local multipass VM (requires multipass)
	@echo -e "$(DARKYELLOW)- Building and installing package into multipass VM...$(NC)"
	@$(MAKE) build
	@$(MAKE) mp-dev

mp-dev: ## Install the current dev snapshot into the multipass VM (requires multipass)
	@echo -e "$(DARKYELLOW)- Installing package into multipass VM...$(NC)"
	@if ! multipass info edumatcher-dev >/dev/null 2>&1; then \
		echo -e "$(YELLOW)⚠ Multipass VM 'edumatcher-dev' not found. Building it from scratch...$(NC)"; \
		./deployment/vm/mknode.sh --name edumatcher-dev --dev --snapshot; \
	else \
		echo -e "$(BLUE)Multipass VM 'edumatcher-dev' already exists. Updating edumatcher to current dev-build ...$(NC)"; \
		./deployment/vm/mkupd.sh --vm-name edumatcher-dev; \
	fi
	@echo -e "$(GREEN)✓ Package installed into multipass VM$(NC)"

# ============================================================================================
# Documentation
# ============================================================================================
docs-site: ## Build the MkDocs documentation site into site/
	@echo -e "$(DARKYELLOW)- Building documentation...$(NC)"
	@poetry run mkdocs build
	@echo -e "$(GREEN)✓ Documentation built in site/$(NC)"

docs-serve: ## Serve the documentation site locally with live reload
	@poetry run mkdocs serve

# ============================================================================================
# Web site (web_site/) -- landing site + embedded docs + download page, all derived from the repo
# ============================================================================================
web-site: ## Build the web site (web_site/) incl. embedded docs; self-hosts the books in docs/dist and the wheel in dist/
	@echo -e "$(DARKYELLOW)- Building web site...$(NC)"
	@poetry run python web_site/build.py
	@echo -e "$(GREEN)✓ Web site built in web_site/ (see web_site/README.md)$(NC)"

web-site-serve: ## Fast pages-only web site build, served on http://localhost:8000
	@poetry run python web_site/build.py --no-docs --serve

web-site-upload: ## Upload the built web site via sftp (scripts/mkweb.sh; needs the TIRNEX_ADITUS_FTP_* variables)
	@./scripts/mkweb.sh

# ============================================================================================
# Cleanup
# ============================================================================================
clean-venv: ## Remove the virtual environment
	@echo -e "$(DARKYELLOW)- Removing .venv...$(NC)"
	@rm -rf .venv $(INSTALL_STAMP)
	@echo -e "$(GREEN)✓ Virtual environment removed$(NC)"

clean: ## Remove build artefacts, caches, stamp files (keeps .venv intact)
	@echo -e "$(DARKYELLOW)- Cleaning build artefacts and caches...$(NC)"
	@rm -rf .pytest_cache $(DIST_DIR) $(BUILD_DIR)
	@rm -rf .coverage coverage.xml htmlcov site
	@rm -rf .mypy_cache $(STAMP_DIR)
	@find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@find . -type f -name "*.pyc" -delete
	@echo -e "$(GREEN)✓ Clean completed$(NC)"

maintainer-clean: clean-venv clean ## Full clean including .venv (use before a fresh reinstall)
	@echo -e "$(GREEN)✓ Maintainer clean completed$(NC)"

clean-gh: ## Clean GitHub Actions artefacts (runs clean + removes .github/workflows/.cache)
	./scripts/mkdelghactions.sh --delete --keep 3
	@echo -e "$(DARKYELLOW)- Removing GitHub Actions cache...$(NC)"
	@rm -rf .github/workflows/.cache
	@echo -e "$(GREEN)✓ GitHub Actions artefacts cleaned$(NC)"

# ============================================================================================
# VM - Launch and manage multipass VMs
# ============================================================================================
NODE_NAME := ems
node: ## Launch the multipass VM (requires multipass)
	@if ! multipass info $(NODE_NAME) >/dev/null 2>&1; then \
		echo -e "$(YELLOW)⚠ Multipass VM '$(NODE_NAME)' not found. Building it from scratch...$(NC)"; \
		bash ./deployment/vm/mknode.sh --name $(NODE_NAME); \
	else \
		echo -e "$(BLUE)Multipass VM '$(NODE_NAME)' already exists. Starting it...$(NC)"; \
		multipass start $(NODE_NAME); \
	fi

rebuild_node: ## Rebuild the multipass VM from scratch (requires multipass)
	@if multipass info $(NODE_NAME) >/dev/null 2>&1; then \
		echo -e "$(BLUE)Multipass VM '$(NODE_NAME)' already exists. Deleting it...$(NC)"; \
		multipass delete --purge $(NODE_NAME); \
	fi
	@echo -e "$(YELLOW)⚠ Building multipass VM '$(NODE_NAME)' from scratch...$(NC)"
	@bash ./deployment/vm/mknode.sh --name $(NODE_NAME)

DEVNODE_NAME := dev-ems
devnode: ## Launch the multipass development-workstation VM (requires multipass)
	@if ! multipass info $(DEVNODE_NAME) >/dev/null 2>&1; then \
		echo -e "$(YELLOW)⚠ Multipass VM '$(DEVNODE_NAME)' not found. Building it from scratch...$(NC)"; \
		bash deployment/vm/mkdevnode.sh --name $(DEVNODE_NAME); \
	else \
		echo -e "$(BLUE)Multipass VM '$(DEVNODE_NAME)' already exists. Starting it...$(NC)"; \
		multipass start $(DEVNODE_NAME); \
	fi

rebuild_devnode: ## Rebuild the multipass development-workstation VM from scratch (requires multipass)
	@if multipass info $(DEVNODE_NAME) >/dev/null 2>&1; then \
		echo -e "$(BLUE)Multipass VM '$(DEVNODE_NAME)' already exists. Deleting it...$(NC)"; \
		multipass delete --purge $(DEVNODE_NAME); \
	fi
	@echo -e "$(YELLOW)⚠ Building multipass VM '$(DEVNODE_NAME)' from scratch...$(NC)"
	@bash deployment/vm/mkdevnode.sh --name $(DEVNODE_NAME)



# ============================================================================================
# Git
# ============================================================================================
pull-all: ## Pull all local branches that exist on origin
	@if [ -n "$$(git status --porcelain)" ]; then \
		echo -e "$(RED)✗ Working directory not clean. Commit or stash first.$(NC)"; \
		exit 1; \
	fi
	@echo -e "$(DARKYELLOW)- Fetching from origin...$(NC)"
	@git fetch --prune origin
	@current_branch=$$(git rev-parse --abbrev-ref HEAD); \
	for branch in $$(git branch --format='%(refname:short)'); do \
		if git show-ref --verify --quiet refs/remotes/origin/$$branch; then \
			echo -e "$(BLUE)  Pulling $$branch...$(NC)"; \
			git checkout $$branch && git pull origin $$branch || \
				echo -e "$(RED)  ✗ Failed to pull $$branch$(NC)"; \
		else \
			echo -e "$(YELLOW)  ⚠ Skipping $$branch (not on origin)$(NC)"; \
		fi; \
	done; \
	git checkout $$current_branch
	@echo -e "$(GREEN)✓ All branches pulled$(NC)"

### End of Makefile
