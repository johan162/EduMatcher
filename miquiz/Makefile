# miquiz developer targets. Run from this directory; Poetry uses ./.venv.
SHELL := $(shell which bash)
.SHELLFLAGS := -euo pipefail -c
.DEFAULT_GOAL := help

SRC := src tests

.PHONY: help test lint run container-build container-test

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-8s %s\n", $$1, $$2}'

test: ## Run the test suite in parallel, coverage >= 85 %
	poetry run pytest -n logical

lint: ## Check formatting (black), lint (flake8) and types (mypy, pyright)
	poetry run black --check $(SRC)
	poetry run flake8 $(SRC)
	poetry run mypy $(SRC)
	poetry run pyright

run: ## Run miquiz-srv on 0.0.0.0:8700 with ./miquiz-data
	poetry run miquiz-srv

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
