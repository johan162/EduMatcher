# web-apps/Makefile — orchestrate log-gui, terminal-gui, trader-gui, book-gui, dash-gui, clearing-gui and audit-gui together.
#
# The key variable is VM_BACKEND_IP: set it to the IP of the VM (or host)
# running the EduMatcher backend processes. Every GUI container is then
# pointed at that IP automatically. Without it, each app falls back to its
# own default (host.docker.internal), which is correct for Docker Desktop.
#
# Usage:
#
#   # All seven GUIs, backend on Docker Desktop host (default):
#   make up
#
#   # All seven GUIs, backend in a separate VM:
#   make up VM_BACKEND_IP=192.168.64.10
#
#   # Or export once for the shell session:
#   export VM_BACKEND_IP=192.168.64.10
#   make up
#   make down
#   make logs
#
# book-gui cannot start without the read-only API key (it reads everything
# through pm-api-gwy). Its own `make up` finds the key in the deployed
# configuration via EDUMATCHER_DATA_DIR, which only works when the backend runs
# on this host; for a backend in a VM pass it explicitly:
#
#   make up VM_BACKEND_IP=192.168.64.10 PM_BOOK_API_KEY=key-readonly-...
#
# dash-gui reads pm-monitor's snapshot feed (5611) at VM_BACKEND_IP, and its
# history from metrics.db in EDUMATCHER_DATA_DIR, mounted read-only. With a
# backend in a VM that directory is not on this host: the dashboard is live,
# but its charts have no history unless the VM's data directory is mounted
# here and EDUMATCHER_DATA_DIR points at it.
#
# Individual apps can still be driven from their own directories; this
# Makefile is purely additive.

# --------------------------------------------------------------------------------------------
# Make behaviour
# --------------------------------------------------------------------------------------------
.DEFAULT_GOAL := help
.DELETE_ON_ERROR:
SHELL        := $(shell which bash)
.SHELLFLAGS  := -euo pipefail -c
.ONESHELL:

# --------------------------------------------------------------------------------------------
# Variables
# --------------------------------------------------------------------------------------------

# IP of the VM (or host) running the EduMatcher backend processes.
# Override on the command line or via the environment:
#   make up VM_BACKEND_IP=192.168.64.10
VM_BACKEND_IP ?= $(shell multipass info edumatcher-vm | grep IP |  grep -oE '[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+')

# Print IP Address of backend
print-backend-ip: ## Print the IP address of the backend VM (if any)
	@if [[ -n "$(VM_BACKEND_IP)" ]]; then \
		echo -e "$(YELLOW)- EduMatcher backend VM IP: $(VM_BACKEND_IP)$(NC)"; \
	else \
		echo -e "$(RED)- EduMatcher backend VM IP not set; using host.docker.internal$(NC)"; \
	fi

# Derive per-app environment variables from VM_BACKEND_IP when set.
# When not set, each compose file's own default (host.docker.internal) applies.
ifdef VM_BACKEND_IP
  # log-gui: pm-log-srv host, pm-md-gwy (CALF, session phase)
  LOG_GUI_ENV := LOG_SRV_HOST=$(VM_BACKEND_IP) \
                 CALF_HOST=$(VM_BACKEND_IP)
  # terminal-gui: pm-md-gwy (CALF), pm-api-gwy (REST), pm-log-srv
  TERMINAL_GUI_ENV := CALF_HOST=$(VM_BACKEND_IP) \
                      API_GATEWAY_URL=http://$(VM_BACKEND_IP):8081 \
                      LOG_SRV_HOST=$(VM_BACKEND_IP)
  # trader-gui: pm-api-gwy REST/WS proxy target
  TRADER_GUI_ENV := API_PROXY_TARGET=http://$(VM_BACKEND_IP):8080
  # clearing-gui: pm-api-gwy REST proxy target (the desk instance)
  CLEARING_GUI_ENV := API_PROXY_TARGET=http://$(VM_BACKEND_IP):8080
  # audit-gui: pm-api-gwy REST proxy target (an ADMIN-serving instance)
  AUDIT_GUI_ENV := API_PROXY_TARGET=http://$(VM_BACKEND_IP):8080
  # book-gui: pm-api-gwy (market-data WS + REST, dashboards instance), pm-md-gwy (CALF, session phase), pm-log-srv
  BOOK_GUI_ENV := API_GATEWAY_URL=http://$(VM_BACKEND_IP):8081 \
                  CALF_HOST=$(VM_BACKEND_IP) \
                  LOG_SRV_HOST=$(VM_BACKEND_IP)
  # dash-gui: pm-monitor's PUB socket, pm-md-gwy (CALF, session phase), pm-api-gwy (timetable), pm-log-srv
  DASH_GUI_ENV := MONITOR_HOST=$(VM_BACKEND_IP) \
                  API_GATEWAY_URL=http://$(VM_BACKEND_IP):8081 \
                  CALF_HOST=$(VM_BACKEND_IP) \
                  LOG_SRV_HOST=$(VM_BACKEND_IP)
else
  LOG_GUI_ENV      :=
  TERMINAL_GUI_ENV :=
  TRADER_GUI_ENV   :=
  CLEARING_GUI_ENV :=
  AUDIT_GUI_ENV    :=
  BOOK_GUI_ENV     :=
  DASH_GUI_ENV     :=
endif

# Directories
LOG_GUI_DIR      := log-gui
TERMINAL_GUI_DIR := terminal-gui
TRADER_GUI_DIR   := trader-gui
BOOK_GUI_DIR     := book-gui
DASH_GUI_DIR     := dash-gui
CLEARING_GUI_DIR := clearing-gui
AUDIT_GUI_DIR    := audit-gui

# Colours
RED       := \033[0;31m
GREEN     := \033[0;32m
YELLOW    := \033[1;33m
BLUE      := \033[0;34m
CYAN      := \033[1;36m
NC        := \033[0m

.PHONY: help shell-sync shell-check shell-geometry up down restart logs-log logs-terminal logs-trader logs-book logs-dash logs-clearing logs-audit ps \
        up-log up-terminal up-trader up-book up-dash up-clearing up-audit \
        down-log down-terminal down-trader down-book down-dash down-clearing down-audit

# --------------------------------------------------------------------------------------------
# Help
# --------------------------------------------------------------------------------------------
help: ## Show this help
	@echo ""
	@echo -e "$(CYAN)EduMatcher web-apps orchestration$(NC)"
	@echo ""
	@echo -e "$(YELLOW)Key variable:$(NC)"
	@echo -e "  $(BLUE)VM_BACKEND_IP$(NC)   IP of the VM running the EduMatcher backend."
	@echo -e "               Leave unset for Docker Desktop (uses host.docker.internal)."
	@echo -e "               Example: make up VM_BACKEND_IP=192.168.64.10"
	@echo ""
	@echo -e "$(YELLOW)Targets:$(NC)"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
	  | awk 'BEGIN {FS = ":.*?## "}; {printf "  $(BLUE)%-18s$(NC) %s\n", $$1, $$2}' \
	  | sort
	@echo ""

# --------------------------------------------------------------------------------------------
# The shared top bar, login page and settings (web-apps/shared)
# --------------------------------------------------------------------------------------------
APPS := audit-gui book-gui clearing-gui config-gui dash-gui log-gui terminal-gui trader-gui

shell-sync: ## Copy the shared frame (shared/) into every application
	@node shared/sync.mjs

shell-check: ## Fail if an application's copy of the shared frame differs
	@node shared/sync.mjs --check

shell-geometry: shell-check ## Build all eight and check their top bars in headless Chrome
	@for app in $(APPS); do echo "- building $$app"; (cd $$app && npm run build --workspaces --if-present >/dev/null); done
	@node shared/geometry.mjs

# --------------------------------------------------------------------------------------------
# All-at-once targets
# --------------------------------------------------------------------------------------------
up: up-log up-terminal up-trader up-book up-dash up-clearing up-audit ## Start all seven GUI containers (set VM_BACKEND_IP for a remote VM)

down: down-log down-terminal down-trader down-book down-dash down-clearing down-audit ## Stop and remove all seven GUI containers

restart: down up ## Restart all seven GUI containers

ps: ## Show container status for all seven apps
	@echo -e "$(CYAN)--- log-gui ---$(NC)"
	@$(MAKE) -C $(LOG_GUI_DIR) ps
	@echo -e "$(CYAN)--- terminal-gui ---$(NC)"
	@$(MAKE) -C $(TERMINAL_GUI_DIR) ps
	@echo -e "$(CYAN)--- trader-gui ---$(NC)"
	@$(MAKE) -C $(TRADER_GUI_DIR) ps
	@echo -e "$(CYAN)--- book-gui ---$(NC)"
	@$(MAKE) -C $(BOOK_GUI_DIR) ps
	@echo -e "$(CYAN)--- dash-gui ---$(NC)"
	@$(MAKE) -C $(DASH_GUI_DIR) ps
	@echo -e "$(CYAN)--- clearing-gui ---$(NC)"
	@$(MAKE) -C $(CLEARING_GUI_DIR) ps
	@echo -e "$(CYAN)--- audit-gui ---$(NC)"
	@$(MAKE) -C $(AUDIT_GUI_DIR) ps

# --------------------------------------------------------------------------------------------
# Per-app targets
# --------------------------------------------------------------------------------------------
up-log: ## Start log-gui container
	@if [[ -n "$(VM_BACKEND_IP)" ]]; then \
		echo -e "$(YELLOW)- log-gui backend: $(VM_BACKEND_IP)$(NC)"; \
	fi
	@env $(LOG_GUI_ENV) $(MAKE) -C $(LOG_GUI_DIR) up

up-terminal: ## Start terminal-gui container
	@if [[ -n "$(VM_BACKEND_IP)" ]]; then \
		echo -e "$(YELLOW)- terminal-gui backend: $(VM_BACKEND_IP)$(NC)"; \
	fi
	@env $(TERMINAL_GUI_ENV) $(MAKE) -C $(TERMINAL_GUI_DIR) up

up-trader: ## Start trader-gui container
	@if [[ -n "$(VM_BACKEND_IP)" ]]; then \
		echo -e "$(YELLOW)- trader-gui backend: $(VM_BACKEND_IP)$(NC)"; \
	fi
	@env $(TRADER_GUI_ENV) $(MAKE) -C $(TRADER_GUI_DIR) up

up-book: ## Start book-gui container (needs the read-only key — see the header)
	@if [[ -n "$(VM_BACKEND_IP)" ]]; then \
		echo -e "$(YELLOW)- book-gui backend: $(VM_BACKEND_IP)$(NC)"; \
	fi
	@env $(BOOK_GUI_ENV) $(MAKE) -C $(BOOK_GUI_DIR) up

up-dash: ## Start dash-gui container (needs pm-monitor; history from EDUMATCHER_DATA_DIR — see the header)
	@if [[ -n "$(VM_BACKEND_IP)" ]]; then \
		echo -e "$(YELLOW)- dash-gui backend: $(VM_BACKEND_IP)$(NC)"; \
	fi
	@env $(DASH_GUI_ENV) $(MAKE) -C $(DASH_GUI_DIR) up

up-clearing: ## Start clearing-gui container
	@if [[ -n "$(VM_BACKEND_IP)" ]]; then \
		echo -e "$(YELLOW)- clearing-gui backend: $(VM_BACKEND_IP)$(NC)"; \
	fi
	@env $(CLEARING_GUI_ENV) $(MAKE) -C $(CLEARING_GUI_DIR) up

up-audit: ## Start audit-gui container (ADMIN keys only)
	@if [[ -n "$(VM_BACKEND_IP)" ]]; then \
		echo -e "$(YELLOW)- audit-gui backend: $(VM_BACKEND_IP)$(NC)"; \
	fi
	@env $(AUDIT_GUI_ENV) $(MAKE) -C $(AUDIT_GUI_DIR) up

down-log: ## Stop log-gui container
	@$(MAKE) -C $(LOG_GUI_DIR) down

down-terminal: ## Stop terminal-gui container
	@$(MAKE) -C $(TERMINAL_GUI_DIR) down

down-trader: ## Stop trader-gui container
	@$(MAKE) -C $(TRADER_GUI_DIR) down

down-book: ## Stop book-gui container
	@$(MAKE) -C $(BOOK_GUI_DIR) down

down-dash: ## Stop dash-gui container
	@$(MAKE) -C $(DASH_GUI_DIR) down

down-clearing: ## Stop clearing-gui container
	@$(MAKE) -C $(CLEARING_GUI_DIR) down

down-audit: ## Stop audit-gui container
	@$(MAKE) -C $(AUDIT_GUI_DIR) down

# --------------------------------------------------------------------------------------------
# Log tailing (each in its own invocation — use separate terminals for live tailing)
# --------------------------------------------------------------------------------------------
logs-log: ## Follow log-gui container logs
	@$(MAKE) -C $(LOG_GUI_DIR) logs

logs-terminal: ## Follow terminal-gui container logs
	@$(MAKE) -C $(TERMINAL_GUI_DIR) logs

logs-trader: ## Follow trader-gui container logs
	@$(MAKE) -C $(TRADER_GUI_DIR) logs

logs-book: ## Follow book-gui container logs
	@$(MAKE) -C $(BOOK_GUI_DIR) logs

logs-dash: ## Follow dash-gui container logs
	@$(MAKE) -C $(DASH_GUI_DIR) logs

logs-clearing: ## Follow clearing-gui container logs
	@$(MAKE) -C $(CLEARING_GUI_DIR) logs

logs-audit: ## Follow audit-gui container logs
	@$(MAKE) -C $(AUDIT_GUI_DIR) logs
