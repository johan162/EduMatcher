# miquiz developer targets. Run from this directory; Poetry uses ./.venv.
SHELL := $(shell which bash)
.SHELLFLAGS := -euo pipefail -c
.ONESHELL:
.DEFAULT_GOAL := help
.DELETE_ON_ERROR:

SRC := src tests docs-build

# ============================================================================================
# Colors & formatting
# ============================================================================================
BLACK_COLOR := \033[0;30m
RED         := \033[0;31m
GREEN       := \033[0;32m
DARKYELLOW  := \033[0;33m
BLUE        := \033[0;34m
YELLOW      := \033[1;33m
BRIGHTCYAN  := \033[1;36m
NC          := \033[0m

# ============================================================================================
# Tool availability
# ============================================================================================
POETRY := $(shell command -v poetry 2>/dev/null)
ifeq ($(POETRY),)
    $(error poetry not found. Install with: pip install poetry)
endif

STAMP_DIR      := .makefile-stamps
$(shell mkdir -p $(STAMP_DIR))
INSTALL_STAMP  := $(STAMP_DIR)/install-stamp

.PHONY: help install reinstall clean-venv rm-venv list-venv info-venv clean maintainer-clean \
test test-short lint format typecheck check run bump release ci-verify ci-verify-start \
dist wheel-test container-build container-test container-push installer-test \
docs-all docs-pdf docs-bundle docs-epub docs-html docs-serve docs-cover docs-clean docs-check-tools

# ============================================================================================
# Help
# ============================================================================================
define print_section
	@echo ""
	@echo -e "$(BRIGHTCYAN)$1:$(NC)"
	@grep -E '^($(2)):.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  $(BLUE)%-24s$(NC) %s\n", $$1, $$2}' | sort
endef

help: ## Show this help message
	@echo -e "$(DARKYELLOW)miquiz — Makefile targets$(NC)"
	$(call print_section,Project Setup,install|reinstall|info-venv|list-venv|rm-venv|run)
	$(call print_section,Code Quality,check|lint|format|typecheck|test|test-short)
	$(call print_section,Release,bump|release|ci-verify|ci-verify-start)
	$(call print_section,Build & Packaging,dist|wheel-test|container-build|container-test|container-push|installer-test)
	$(call print_section,Documentation,docs-all|docs-pdf|docs-bundle|docs-epub|student-handout|docs-html|docs-serve|docs-cover)
	$(call print_section,Cleanup,clean|clean-venv|maintainer-clean|docs-clean)
	@echo ""

# ============================================================================================
# Development environment
# ============================================================================================
$(INSTALL_STAMP): pyproject.toml poetry.lock Makefile
	@echo -e "$(DARKYELLOW)- Installing Python dependencies...$(NC)"
	@$(POETRY) config virtualenvs.in-project true --local
	@$(POETRY) install --with dev,docs
	@if [ ! -f .venv/bin/activate ]; then \
		echo -e "$(RED)✗ Virtual environment not created. Check Poetry installation.$(NC)"; exit 1; \
	fi
	@touch $@
	@echo -e "$(GREEN)✓ miquiz dependencies installed$(NC)"

install: $(INSTALL_STAMP) ## Install project dependencies into .venv
	@:

info-venv: ## List the current virtual environment path
	@$(POETRY) env info --path

list-venv: ## List all virtual environments managed by Poetry
	@$(POETRY) env list --full-path

rm-venv: ## Remove all virtual environments managed by Poetry
	@$(POETRY) env remove --all
	@rm -rf .venv
	@rm -f $(INSTALL_STAMP)
	@echo -e "$(GREEN)✓ All virtual environments removed$(NC)"

clean-venv: ## Remove the virtual environment
	@echo -e "$(DARKYELLOW)- Removing .venv...$(NC)"
	@rm -rf .venv $(INSTALL_STAMP)
	@echo -e "$(GREEN)✓ Virtual environment removed$(NC)"

reinstall: clean-venv install ## Remove .venv and reinstall from scratch
	@echo -e "$(GREEN)✓ miquiz reinstalled$(NC)"

run: ## Run miquiz-srv on 0.0.0.0:8700 with ./miquiz-data
	$(POETRY) run miquiz-srv

# ============================================================================================
# Code quality
# ============================================================================================
test: ## Run the test suite in parallel, coverage >= 85 %
	@echo -e "$(DARKYELLOW)- Running test suite...$(NC)"
	@$(POETRY) run pytest -n logical
	@echo -e "$(GREEN)✓ Tests passed$(NC)"

test-short: ## Run tests quickly with no coverage
	@echo -e "$(DARKYELLOW)- Running short test suite...$(NC)"
	@$(POETRY) run pytest -q --no-cov
	@echo -e "$(GREEN)✓ Tests passed$(NC)"

format: ## Check Python formatting with Black
	@$(POETRY) run black --check $(SRC)

lint: ## Run Flake8 and Black checks
	@$(POETRY) run black --check $(SRC)
	@$(POETRY) run flake8 $(SRC)

typecheck: ## Run mypy and pyright
	@$(POETRY) run mypy $(SRC)
	@$(POETRY) run pyright

check: ## Run formatting, linting, type checking and tests
	$(MAKE) -j 4 lint typecheck test

# ============================================================================================
# Release
# ============================================================================================
bump: ## Set, commit and push a new version: make bump V=0.2.3 (ARGS=--dry-run to check first)
	scripts/mkbump.sh $(V) $(ARGS)

release: ## Tag and publish the version in pyproject.toml (ARGS=--dry-run to check first)
	scripts/mkrelease.sh $(ARGS)

# Verify-only run of the publish workflow on GitHub (no tag, nothing pushed).
# BRANCH defaults to the current branch; push it first.
BRANCH ?= $(shell git symbolic-ref --short HEAD 2>/dev/null || echo develop)

ci-verify: ## Run the publish workflow verify-only on BRANCH (default: current) and watch it
	scripts/ci-verify.sh --branch $(BRANCH)

ci-verify-start: ## Start the verify-only run on BRANCH without waiting for it
	scripts/ci-verify.sh --branch $(BRANCH) --no-wait

# ============================================================================================
# Cleanup
# ============================================================================================
clean: ## Remove build artefacts, caches and stamp files (keeps .venv intact)
	@echo -e "$(DARKYELLOW)- Cleaning build artefacts and caches...$(NC)"
	@rm -rf dist .build-docs .pytest_cache .mypy_cache .ruff_cache
	@rm -rf .coverage coverage.xml htmlcov site docs/downloads $(STAMP_DIR)
	@find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@find . -type f -name "*.pyc" -delete
	@echo -e "$(GREEN)✓ Clean completed$(NC)"

maintainer-clean: clean-venv clean ## Full clean including .venv
	@echo -e "$(GREEN)✓ Maintainer clean completed$(NC)"

# --- the PyPI package (docs/install-package.md) -------------------------------------
# Built into dist/pypi, not dist/: the handbook writes to dist/docs.
PYTHON ?= python3.14

dist: ## Build the wheel and sdist into dist/pypi (what PyPI gets)
	rm -rf dist/pypi
	$(POETRY) build --output dist/pypi

wheel-test: dist ## Build, then install the wheel in a fresh venv and smoke-test it (PYTHON=python3.14)
	PYTHON=$(PYTHON) scripts/wheel-smoke.sh dist/pypi

# --- container (design §12.3) ----------------------------------------------------------
ENGINE ?= podman
IMAGE ?= localhost/miquiz
VERSION := $(shell python3 -c "import tomllib; print(tomllib.load(open('pyproject.toml', 'rb'))['project']['version'])")
REVISION := $(shell git rev-parse --short HEAD 2>/dev/null || echo unknown)
# On networks that intercept TLS, the proxy CA is passed to pip as a build
# secret (never stored in the image). Set BUILD_CA= to build without one.
BUILD_CA ?= $(SSL_CERT_FILE)
# Podman drops HEALTHCHECK from OCI-format images; the docker format keeps it.
FORMAT_FLAG := $(if $(filter podman,$(ENGINE)),--format docker)
comma := ,
SECRET_FLAG := $(if $(BUILD_CA),--secret id=build_ca$(comma)src=$(BUILD_CA))

container-build: ## Build the image as $(IMAGE):<version> and :dev (ENGINE=podman|docker)
	$(ENGINE) build $(FORMAT_FLAG) $(SECRET_FLAG) \
		--build-arg VERSION=$(VERSION) --build-arg REVISION=$(REVISION) \
		-t $(IMAGE):$(VERSION) -t $(IMAGE):dev -f Containerfile .

container-test: container-build ## Build, then run the container smoke test
	ENGINE=$(ENGINE) IMAGE=$(IMAGE):dev scripts/container-smoke.sh

installer-test: container-build ## Build, then run deploy/install.sh + miquiz.sh end to end
	ENGINE=$(ENGINE) IMAGE_REPO=$(IMAGE) VERSION=$(VERSION) scripts/installer-smoke.sh

# A local, single-architecture push for trying a pre-release on the classroom
# server (design §12.4). Releases are published by publish-miquiz-image.yml
# on a miquiz-v* tag, for amd64 and arm64; this never pushes `latest`.
REGISTRY_IMAGE ?= ghcr.io/johan162/miquiz
# Podman can ask whether it is logged in; Docker succeeds without a prompt
# only when it has stored credentials.
LOGIN_CHECK := $(if $(filter podman,$(ENGINE)),$(ENGINE) login --get-login ghcr.io,$(ENGINE) login ghcr.io </dev/null)

container-push: ## Build, then push $(REGISTRY_IMAGE):<version> for this machine only
	@if [[ "$(VERSION)" == latest || -z "$(VERSION)" ]]; then \
		echo "container-push: refusing to push '$(VERSION)'; only a version tag" >&2; exit 1; fi
	@if ! $(LOGIN_CHECK) >/dev/null 2>&1; then \
		echo "container-push: not logged in to ghcr.io. Run: $(ENGINE) login ghcr.io" >&2; \
		echo "  (user: your GitHub name; password: a token with write:packages)" >&2; exit 1; fi
	$(MAKE) container-build
	$(ENGINE) tag $(IMAGE):$(VERSION) $(REGISTRY_IMAGE):$(VERSION)
	$(ENGINE) push $(REGISTRY_IMAGE):$(VERSION)

# --- the handbook: PDF (4 variants), EPUB and the MkDocs site ---------------------------
# Self-contained: everything it uses is in docs-build/ (templates, Lua filters,
# cover, vendored font) and the optional Poetry group `docs` (MkDocs, Material,
# Pillow). System tools: pandoc 3.8+, xelatex with the usual LaTeX packages and
# the DejaVu fonts, and Chrome or Chromium for the cover. See docs-build/README.md.
DOCS_KIT := docs-build
DOCS_BUILD := .build-docs
DOCS_DIST := dist/docs
DOCS_DOWNLOADS := docs/downloads
DOCS_PY := $(POETRY) run python
BOOK := miquiz-handbook
BOOK_VARIANTS := a4 b5 dark_a4 dark_b5
BOOK_META = $(shell python3 $(DOCS_KIT)/assemble.py --meta $(1))
BOOK_INPUTS := $(shell python3 $(DOCS_KIT)/assemble.py --sources 2>/dev/null)
BOOK_PDFS := $(foreach v,$(BOOK_VARIANTS),$(DOCS_DIST)/$(BOOK)_$(v)-$(VERSION).pdf)
BOOK_EPUB := $(DOCS_DIST)/$(BOOK)-$(VERSION).epub
# The four PDFs in one zip: a release asset of the EduMatcher GitHub release.
BOOK_BUNDLE := $(DOCS_DIST)/$(BOOK)-bundle-$(VERSION).zip
BOOK_COVER_PNG := $(DOCS_BUILD)/cover.png
BOOK_COVER := $(DOCS_BUILD)/cover.jpg
STUDENT_SOURCE := docs/student-guide.md
STUDENT_BUILD := $(DOCS_BUILD)/student
STUDENT_PDF_BUILD := $(DOCS_BUILD)/student-pdf
STUDENT_MD := $(STUDENT_BUILD)/student-guide.md
STUDENT_PDF := $(DOCS_DIST)/miquiz-student-handout-a4-$(VERSION).pdf
STUDENT_EPUB := $(DOCS_DIST)/miquiz-student-handout-$(VERSION).epub
STUDENT_COVER_PNG := $(DOCS_BUILD)/student-cover.png
STUDENT_COVER := $(DOCS_BUILD)/student-cover.jpg
BOOK_FONTS := $(abspath $(DOCS_KIT)/cover/fonts)
BOOK_FILTERS := --lua-filter $(DOCS_KIT)/filters/parts.lua \
	--lua-filter $(DOCS_KIT)/filters/pagebreaks.lua \
	--lua-filter $(DOCS_KIT)/filters/admonitions.lua
LATEX_ENGINE ?= xelatex

docs-all: docs-pdf docs-bundle docs-epub student-handout docs-html ## Build the handbook and student handout

docs-pdf: docs-check-tools $(BOOK_PDFS) ## Build the handbook PDFs (A4, B5, each light and dark)

docs-bundle: $(BOOK_BUNDLE) ## Zip the four handbook PDFs into one bundle

docs-epub: $(BOOK_EPUB) ## Build the handbook EPUB

student-handout: docs-check-tools $(STUDENT_PDF) $(STUDENT_EPUB) ## Build the A4 PDF and EPUB for students

docs-cover: $(BOOK_COVER) ## Render the cover image

docs-check-tools:
	@for tool in pandoc $(LATEX_ENGINE); do \
		command -v $$tool >/dev/null || { echo "docs: $$tool not found (see docs-build/README.md)" >&2; exit 1; }; done

$(BOOK_COVER): $(BOOK_COVER_PNG)
	$(DOCS_PY) $(DOCS_KIT)/assemble.py --cover $< $@

$(BOOK_COVER_PNG): $(DOCS_KIT)/cover/cover-template.html $(DOCS_KIT)/cover/render-cover.sh $(wildcard $(DOCS_KIT)/cover/fonts/*.otf) pyproject.toml $(DOCS_KIT)/book.toml
	@echo "docs: rendering the cover"
	$(DOCS_KIT)/cover/render-cover.sh $@ v$(VERSION) "$(call BOOK_META,subtitle)"

$(STUDENT_COVER): $(STUDENT_COVER_PNG)
	$(DOCS_PY) $(DOCS_KIT)/assemble.py --cover $< $@

$(STUDENT_COVER_PNG): $(DOCS_KIT)/cover/cover-template.html $(DOCS_KIT)/cover/render-cover.sh $(wildcard $(DOCS_KIT)/cover/fonts/*.otf) pyproject.toml
	@echo "docs: rendering the student handout cover"
	$(DOCS_KIT)/cover/render-cover.sh $@ v$(VERSION) \
		"How to sign in, take practice exams and real exams, review results and certificates" \
		"Student Handout" "Student Guide" "Student Handout"

$(STUDENT_MD): $(STUDENT_SOURCE) $(DOCS_KIT)/assemble.py
	@echo "docs: assembling the student handout"
	mkdir -p $(STUDENT_BUILD)
	$(DOCS_PY) $(DOCS_KIT)/assemble.py --source $(abspath $(STUDENT_SOURCE)) --out $@ --images $(STUDENT_BUILD)/images

# One Markdown file for the whole book, with links between guides turned into
# internal anchors and the screenshots converted to PNG (images/).
$(DOCS_BUILD)/book.md: $(BOOK_INPUTS) $(DOCS_KIT)/assemble.py
	@echo "docs: assembling the book"
	$(DOCS_PY) $(DOCS_KIT)/assemble.py --out $@ --images $(DOCS_BUILD)/images

# $(1) variant, $(2) paper format for pagebreaks.lua
define BOOK_PDF_RULE
$(DOCS_DIST)/$(BOOK)_$(1)-$(VERSION).pdf: $(DOCS_BUILD)/book.md $(BOOK_COVER) $(DOCS_KIT)/templates/$(1).tex.in \
		$(DOCS_KIT)/latex-tables.tex $(DOCS_KIT)/latex-table-rules.awk $(wildcard $(DOCS_KIT)/filters/*.lua)
	@echo "docs: building $$(notdir $$@)"
	rm -rf $(DOCS_BUILD)/$(1) && mkdir -p $(DOCS_BUILD)/$(1)/assets $(DOCS_DIST)
	ln -s ../images $(DOCS_BUILD)/$(1)/images
	cp $(BOOK_COVER) $(DOCS_BUILD)/$(1)/assets/cover.jpg
	pandoc --from=markdown --to=latex --top-level-division=chapter --syntax-highlighting=none \
		$(BOOK_FILTERS) --metadata paper_format=$(2) $(DOCS_BUILD)/book.md -o $(DOCS_BUILD)/$(1)/body.tex
	sed -i.bak 's/\\def\\LTcaptype{none}/\\def\\LTcaptype{table}/g' $(DOCS_BUILD)/$(1)/body.tex
	awk -f $(DOCS_KIT)/latex-table-rules.awk $(DOCS_BUILD)/$(1)/body.tex > $(DOCS_BUILD)/$(1)/body.ruled.tex
	sed -e 's|@@VERSION@@|v$(VERSION)|g' \
		-e 's|@@BOOK_TITLE@@|$$(call BOOK_META,title)|g' \
		-e 's|@@BOOK_SUBTITLE@@|$$(call BOOK_META,subtitle)|g' \
		-e 's|@@AUTHOR@@|$$(call BOOK_META,author)|g' \
		-e 's|@@FONT_DIR@@|$(BOOK_FONTS)|g' $(DOCS_KIT)/templates/$(1).tex.in \
	| awk -v body="$(DOCS_BUILD)/$(1)/body.ruled.tex" \
		'/%%__BOOK_CONTENT__%%/ { while ((getline line < body) > 0) print line; close(body); done = 1; next } { print } END { if (!done) exit 2 }' \
		> $(DOCS_BUILD)/$(1)/report.tex
	cd $(DOCS_BUILD)/$(1)
	@for pass in 1 2; do \
		echo "docs: xelatex pass $$$${pass} for $$(notdir $$@)"; \
		TEXINPUTS="$(abspath $(DOCS_KIT))//:" $(LATEX_ENGINE) -interaction=nonstopmode -halt-on-error report.tex \
			> xelatex-pass$$$$pass.log 2>&1 \
		|| { echo -e "$(RED)✗ xelatex pass $$$${pass} failed for $(1).$(NC)" >&2; \
		     tail -40 xelatex-pass$$$$pass.log >&2; exit 1; }; \
	done
	@if grep -n "Missing character" report.log >/dev/null; then \
		echo -e "$(RED)✗ xelatex found a missing character in $(1).$(NC)" >&2; exit 1; \
	fi
	@if [ ! -f report.pdf ]; then \
		echo -e "$(RED)✗ xelatex did not create report.pdf in $(DOCS_BUILD)/$(1)$(NC)" >&2; exit 1; \
	fi
	cp report.pdf $(abspath $$@)
	@echo -e "$(GREEN)✓ Document PDF built: $(BRIGHTCYAN)$$(notdir $$@)$(GREEN)$(NC)"
endef
$(eval $(call BOOK_PDF_RULE,a4,a4))
$(eval $(call BOOK_PDF_RULE,b5,b5))
$(eval $(call BOOK_PDF_RULE,dark_a4,a4))
$(eval $(call BOOK_PDF_RULE,dark_b5,b5))

$(STUDENT_PDF): $(STUDENT_MD) $(STUDENT_COVER) $(DOCS_KIT)/templates/a4.tex.in \
		$(DOCS_KIT)/latex-tables.tex $(DOCS_KIT)/latex-table-rules.awk $(wildcard $(DOCS_KIT)/filters/*.lua)
	@echo "docs: building $(notdir $@)"
	rm -rf $(STUDENT_PDF_BUILD) && mkdir -p $(STUDENT_PDF_BUILD)/assets $(DOCS_DIST)
	ln -s ../student/images $(STUDENT_PDF_BUILD)/images
	cp $(STUDENT_COVER) $(STUDENT_PDF_BUILD)/assets/cover.jpg
	pandoc --from=markdown --to=latex --top-level-division=chapter --syntax-highlighting=none \
		$(BOOK_FILTERS) --metadata paper_format=a4 $(STUDENT_MD) -o $(STUDENT_PDF_BUILD)/body.tex
	sed -i.bak 's/\\def\\LTcaptype{none}/\\def\\LTcaptype{table}/g' $(STUDENT_PDF_BUILD)/body.tex
	awk -f $(DOCS_KIT)/latex-table-rules.awk $(STUDENT_PDF_BUILD)/body.tex > $(STUDENT_PDF_BUILD)/body.ruled.tex
	sed -e 's|@@VERSION@@|v$(VERSION)|g' \
		-e 's|@@BOOK_TITLE@@|miquiz Student Handout|g' \
		-e 's|@@BOOK_SUBTITLE@@|How to use miquiz as a student|g' \
		-e 's|@@AUTHOR@@|Johan Persson|g' \
		-e 's|@@FONT_DIR@@|$(BOOK_FONTS)|g' $(DOCS_KIT)/templates/a4.tex.in \
	| awk -v body="$(STUDENT_PDF_BUILD)/body.ruled.tex" \
		'/%%__BOOK_CONTENT__%%/ { while ((getline line < body) > 0) print line; close(body); done = 1; next } { print } END { if (!done) exit 2 }' \
		> $(STUDENT_PDF_BUILD)/report.tex
	cd $(STUDENT_PDF_BUILD)
	@for pass in 1 2; do \
		echo "docs: xelatex pass $$pass for $(notdir $@)"; \
		TEXINPUTS="$(abspath $(DOCS_KIT))//:" $(LATEX_ENGINE) -interaction=nonstopmode -halt-on-error report.tex \
			> xelatex-pass$$pass.log 2>&1 \
		|| { echo -e "$(RED)✗ xelatex pass $$pass failed for the student handout.$(NC)" >&2; \
		     tail -40 xelatex-pass$$pass.log >&2; exit 1; }; \
	done
	@if grep -n "Missing character" report.log >/dev/null; then \
		echo -e "$(RED)✗ xelatex found a missing character in the student handout.$(NC)" >&2; exit 1; \
	fi
	@if [ ! -f report.pdf ]; then \
		echo -e "$(RED)✗ xelatex did not create the student handout PDF$(NC)" >&2; exit 1; \
	fi
	cp report.pdf $(abspath $@)
	@echo -e "$(GREEN)✓ Student handout PDF built: $(BRIGHTCYAN)$(notdir $@)$(GREEN)$(NC)"

$(STUDENT_EPUB): $(STUDENT_MD) $(STUDENT_COVER) $(DOCS_KIT)/epub.css.in $(DOCS_KIT)/epub_a11y.py $(wildcard $(DOCS_KIT)/filters/*.lua)
	@echo "docs: building $(notdir $@)"
	mkdir -p $(DOCS_DIST)
	sed -e 's/@@EPUB_FIGURE_MAX_WIDTH@@/100%/g' $(DOCS_KIT)/epub.css.in > $(STUDENT_BUILD)/epub.css
	cd $(STUDENT_BUILD) && pandoc --from=markdown-raw_html --to=epub3 --math-method=mathml --syntax-highlighting=none \
		--toc --toc-depth=2 --split-level=1 --css epub.css \
		--epub-cover-image=$(abspath $(STUDENT_COVER)) \
		--epub-embed-font=$(BOOK_FONTS)/Montserrat-SemiBold.otf \
		--epub-embed-font=$(BOOK_FONTS)/Montserrat-Black.otf \
		--metadata title="miquiz Student Handout" \
		--metadata subtitle="How to use miquiz as a student" \
		--metadata author="Johan Persson" \
		--metadata date="$(shell date -u +%Y-%m-%d)" --metadata lang=en-GB \
		$(foreach f,$(BOOK_FILTERS),$(if $(filter --lua-filter,$(f)),$(f),$(abspath $(f)))) \
		student-guide.md -o $(abspath $@)
	$(DOCS_PY) $(abspath $(DOCS_KIT)/epub_a11y.py) $(abspath $@)

# -j: the PDFs only, without their directories. Rebuilt whole, so a stale
# PDF of an older version never lingers in it.
$(BOOK_BUNDLE): $(BOOK_PDFS)
	rm -f $@
	zip -9 -j -q $@ $^

$(BOOK_EPUB): $(DOCS_BUILD)/book.md $(BOOK_COVER) $(DOCS_KIT)/epub.css.in $(DOCS_KIT)/epub_a11y.py $(wildcard $(DOCS_KIT)/filters/*.lua)
	@echo "docs: building $(notdir $@)"
	mkdir -p $(DOCS_DIST)
	sed -e 's/@@EPUB_FIGURE_MAX_WIDTH@@/100%/g' $(DOCS_KIT)/epub.css.in > $(DOCS_BUILD)/epub.css
	cd $(DOCS_BUILD) && pandoc --from=markdown-raw_html --to=epub3 --math-method=mathml --syntax-highlighting=none \
		--toc --toc-depth=2 --split-level=1 --css epub.css \
		--epub-cover-image=cover.jpg \
		--epub-embed-font=$(BOOK_FONTS)/Montserrat-SemiBold.otf \
		--epub-embed-font=$(BOOK_FONTS)/Montserrat-Black.otf \
		--metadata title="$(call BOOK_META,title)" \
		--metadata subtitle="$(call BOOK_META,subtitle) (miquiz $(VERSION))" \
		--metadata author="$(call BOOK_META,author)" \
		--metadata date="$(shell date -u +%Y-%m-%d)" --metadata lang=en-GB \
		$(foreach f,$(BOOK_FILTERS),$(if $(filter --lua-filter,$(f)),$(f),$(abspath $(f)))) \
		book.md -o $(abspath $@)
	$(DOCS_PY) $(abspath $(DOCS_KIT)/epub_a11y.py) $(abspath $@)

# The site, with unversioned copies of the books under docs/downloads/ (git
# ignores them) so the home page links never change with a version bump.
docs-html: docs-pdf docs-epub ## Build the MkDocs site into site/, with the books as downloads
	mkdir -p $(DOCS_DOWNLOADS)
	for v in $(BOOK_VARIANTS); do cp $(DOCS_DIST)/$(BOOK)_$$v-$(VERSION).pdf $(DOCS_DOWNLOADS)/$(BOOK)_$$v.pdf; done
	cp $(BOOK_EPUB) $(DOCS_DOWNLOADS)/$(BOOK).epub
	cp $(BOOK_COVER) $(DOCS_DOWNLOADS)/$(BOOK)-cover.jpg
	$(POETRY) run mkdocs build --strict

docs-serve: ## Serve the site with live reload (books only if built before)
	$(POETRY) run mkdocs serve

docs-clean: ## Remove the handbook build output
	rm -rf $(DOCS_BUILD) $(DOCS_DIST) $(DOCS_DOWNLOADS) site
