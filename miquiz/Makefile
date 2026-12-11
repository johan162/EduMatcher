# miquiz developer targets. Run from this directory; Poetry uses ./.venv.
SHELL := $(shell which bash)
.SHELLFLAGS := -euo pipefail -c
.DEFAULT_GOAL := help

SRC := src tests

.PHONY: help test lint run container-build container-test container-push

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
