# miquiz developer targets. Run from this directory; Poetry uses ./.venv.
SHELL := $(shell which bash)
.SHELLFLAGS := -euo pipefail -c
.DEFAULT_GOAL := help

SRC := src tests docs-build

.PHONY: help test lint run bump release ci-verify ci-verify-start dist wheel-test container-build container-test container-push installer-test

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'

test: ## Run the test suite in parallel, coverage >= 85 %
	poetry run pytest -n logical

lint: ## Check formatting (black), lint (flake8) and types (mypy, pyright)
	poetry run black --check $(SRC)
	poetry run flake8 $(SRC)
	poetry run mypy $(SRC)
	poetry run pyright

run: ## Run miquiz-srv on 0.0.0.0:8700 with ./miquiz-data
	poetry run miquiz-srv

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

# --- the PyPI package (docs/install-package.md) -------------------------------------
# Built into dist/pypi, not dist/: the handbook writes to dist/docs.
PYTHON ?= python3.14

dist: ## Build the wheel and sdist into dist/pypi (what PyPI gets)
	rm -rf dist/pypi
	poetry build --output dist/pypi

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
DOCS_PY := poetry run python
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
BOOK_FONTS := $(abspath $(DOCS_KIT)/cover/fonts)
BOOK_FILTERS := --lua-filter $(DOCS_KIT)/filters/parts.lua \
	--lua-filter $(DOCS_KIT)/filters/pagebreaks.lua \
	--lua-filter $(DOCS_KIT)/filters/admonitions.lua
LATEX_ENGINE ?= xelatex

.PHONY: docs-all docs-pdf docs-bundle docs-epub docs-html docs-serve docs-cover docs-clean docs-check-tools

docs-all: docs-pdf docs-bundle docs-epub docs-html ## Build the handbook: 4 PDFs, their zip, the EPUB and the site

docs-pdf: docs-check-tools $(BOOK_PDFS) ## Build the handbook PDFs (A4, B5, each light and dark)

docs-bundle: $(BOOK_BUNDLE) ## Zip the four handbook PDFs into one bundle

docs-epub: $(BOOK_EPUB) ## Build the handbook EPUB

docs-cover: $(BOOK_COVER) ## Render the cover image

docs-check-tools:
	@for tool in pandoc $(LATEX_ENGINE); do \
		command -v $$tool >/dev/null || { echo "docs: $$tool not found (see docs-build/README.md)" >&2; exit 1; }; done

$(BOOK_COVER): $(BOOK_COVER_PNG)
	$(DOCS_PY) $(DOCS_KIT)/assemble.py --cover $< $@

$(BOOK_COVER_PNG): $(DOCS_KIT)/cover/cover-template.html $(DOCS_KIT)/cover/render-cover.sh $(wildcard $(DOCS_KIT)/cover/fonts/*.otf) pyproject.toml $(DOCS_KIT)/book.toml
	@echo "docs: rendering the cover"
	$(DOCS_KIT)/cover/render-cover.sh $@ v$(VERSION) "$(call BOOK_META,subtitle)"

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
	cd $(DOCS_BUILD)/$(1) && for pass in 1 2; do \
		TEXINPUTS="$(abspath $(DOCS_KIT))//:" $(LATEX_ENGINE) -interaction=nonstopmode -halt-on-error report.tex \
			> latex-pass$$$$pass.log 2>&1 || { tail -40 latex-pass$$$$pass.log >&2; exit 1; }; done
	! grep -n "Missing character" $(DOCS_BUILD)/$(1)/report.log
	cp $(DOCS_BUILD)/$(1)/report.pdf $$@
endef
$(eval $(call BOOK_PDF_RULE,a4,a4))
$(eval $(call BOOK_PDF_RULE,b5,b5))
$(eval $(call BOOK_PDF_RULE,dark_a4,a4))
$(eval $(call BOOK_PDF_RULE,dark_b5,b5))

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
	$(DOCS_PY) $(DOCS_KIT)/epub_a11y.py $@

# The site, with unversioned copies of the books under docs/downloads/ (git
# ignores them) so the home page links never change with a version bump.
docs-html: docs-pdf docs-epub ## Build the MkDocs site into site/, with the books as downloads
	mkdir -p $(DOCS_DOWNLOADS)
	for v in $(BOOK_VARIANTS); do cp $(DOCS_DIST)/$(BOOK)_$$v-$(VERSION).pdf $(DOCS_DOWNLOADS)/$(BOOK)_$$v.pdf; done
	cp $(BOOK_EPUB) $(DOCS_DOWNLOADS)/$(BOOK).epub
	cp $(BOOK_COVER) $(DOCS_DOWNLOADS)/$(BOOK)-cover.jpg
	poetry run mkdocs build --strict

docs-serve: ## Serve the site with live reload (books only if built before)
	poetry run mkdocs serve

docs-clean: ## Remove the handbook build output
	rm -rf $(DOCS_BUILD) $(DOCS_DIST) $(DOCS_DOWNLOADS) site
