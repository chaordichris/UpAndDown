.PHONY: install test test-cov lint fmt check backtest report init-db clean

# Prefer the project environment once it exists; fall back to the bootstrap
# interpreter for first-time installation.
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
PIP := $(PYTHON) -m pip
PYTEST := $(PYTHON) -m pytest
RUFF := $(PYTHON) -m ruff

install:
	$(PIP) install -e ".[dev]"

test:
	$(PYTEST) tests/ -v --tb=short

test-cov:
	$(PYTEST) tests/ --cov=src --cov-report=term-missing

lint:
	$(RUFF) check src/ tests/

fmt:
	$(RUFF) format src/ tests/

check: lint test

init-db:
	$(PYTHON) scripts/init_db.py

backtest:
	@echo "Backtesting is available through scripts/backtest_replay.py and scripts/backtest_review.py."
	@echo "See docs/backtest-artifact-runbook.md for the required fixture and event inputs."

report:
	@echo "Reporting is available through scripts/paper_trade.py report and scripts/phase_gate_check.py."
	@echo "See docs/paper-trading-phase3-proof-runbook.md for the operator workflow."

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	find . -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
	rm -rf .coverage htmlcov/
