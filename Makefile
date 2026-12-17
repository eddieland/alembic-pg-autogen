# Makefile for easy development workflows.
# Note GitHub Actions call uv directly, not this Makefile.

.DEFAULT_GOAL := help

SRC_PATHS := src tests
DOC_PATHS := README.md CHANGELOG.md CLAUDE.md

##@ Development

all: install lint test ## Install, lint, and test (full check)

install: ## Install dependencies
	uv sync --all-extras

# brash runs before ruff. A codemod adds an import unsorted, and ruff then sorts and formats it.
fmt: ## Run autoformatters and autofixers
	uv run mdformat $(DOC_PATHS)
	uv run brash $(SRC_PATHS)
	uv run ruff check --fix $(SRC_PATHS)
	uv run ruff format $(SRC_PATHS)

# codespell reports problems here. It does not change files in `fmt`, because its dictionary does not
# know the vocabulary of this project. With --write-changes, it changed `brin` (a PostgreSQL access
# method) to "bring" in the README. CI runs codespell as a check, and this target does the same.
lint: fmt ## Format, then check spelling (codespell) and types (basedpyright)
	uv run codespell $(SRC_PATHS) $(DOC_PATHS)
	uv run basedpyright --stats $(SRC_PATHS)

test: ## Run tests (unit + integration, requires Docker)
	uv run pytest

test-cov: ## Run tests with coverage report
	uv run pytest --cov --cov-report=term-missing

test-unit: ## Run unit tests only (no Docker required)
	uv run pytest -m "not integration"

##@ Documentation

docs: ## Build HTML documentation
	uv run --group docs sphinx-build --fail-on-warning --keep-going -b html docs docs/_build/html

docs-live: ## Serve docs with live reload (requires sphinx-autobuild)
	uv run --group docs --with sphinx-autobuild sphinx-autobuild docs docs/_build/html

##@ Build & Release

build: ## Build package
	uv build

##@ Maintenance

upgrade: ## Upgrade all dependencies
	uv sync --upgrade --all-extras --dev

clean: ## Remove build artifacts, caches, .venv
	-rm -rf dist/
	-rm -rf *.egg-info/
	-rm -rf .pytest_cache/
	-rm -rf .mypy_cache/
	-rm -rf .coverage htmlcov/ coverage.xml
	-rm -rf .venv/
	-rm -rf docs/_build/
	-find . -type d -name "__pycache__" -exec rm -rf {} +

##@ Help

help: ## Show this help
	@awk 'BEGIN {FS = ":.*##"; printf "\nUsage:\n  make \033[36m<target>\033[0m\n"} \
		/^##@/ { printf "\n\033[1m%s\033[0m\n", substr($$0, 5) } \
		/^[a-zA-Z_-]+:.*?## / { printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
	@echo

.PHONY: all install fmt lint test test-cov test-unit docs docs-live build upgrade clean help
