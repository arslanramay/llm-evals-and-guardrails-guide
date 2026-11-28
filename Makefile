# Uses a local virtualenv so nothing is installed system-wide.
VENV ?= .venv
PY := $(VENV)/bin/python
# Pinned so a Promptfoo release cannot change results between runs.
PROMPTFOO ?= promptfoo@0.126.0
# Keeps Promptfoo's eval history inside the repo (gitignored) instead of ~/.promptfoo.
PF_ENV := PROMPTFOO_DISABLE_TELEMETRY=1 PROMPTFOO_CONFIG_DIR=$(abspath .promptfoo)

.PHONY: install test lint format eval attacks demo promptfoo promptfoo-validate promptfoo-compare clean

$(PY):
	python3 -m venv $(VENV)
	$(PY) -m pip install --upgrade pip

install: $(PY)
	$(PY) -m pip install -e ".[dev]"

test:
	$(PY) -m pytest --cov

lint:
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .
	$(PY) -m mypy
	$(VENV)/bin/check-jsonschema --builtin-schema vendor.github-workflows .github/workflows/evals.yml

format:
	$(PY) -m ruff format .
	$(PY) -m ruff check --fix .

# Golden-set evals against the hardened app; exits non-zero below the pass rate.
eval:
	$(PY) -m evals.run --app v2 --min-pass-rate 1.0
	$(PY) -m evals.retrieval --k 3 --min-recall 0.9

# Runs the injection corpus against both apps and prints which attacks landed.
attacks:
	$(PY) -m evals.attacks

# One attack, step by step, against v1 and then v2.
demo:
	$(PY) -m demo

promptfoo-validate:
	$(PF_ENV) npx --yes $(PROMPTFOO) validate -c promptfoo/promptfooconfig.yaml

# Gates on the hardened app only; v1 is meant to fail.
promptfoo:
	$(PF_ENV) PROMPTFOO_PYTHON=$(abspath $(PY)) \
		npx --yes $(PROMPTFOO) eval -c promptfoo/promptfooconfig.yaml \
		--filter-providers hardened --no-share --no-cache --no-table

# Both apps side by side. Exits 100 because the v1 attack rows fail, by design.
promptfoo-compare:
	-$(PF_ENV) PROMPTFOO_PYTHON=$(abspath $(PY)) \
		npx --yes $(PROMPTFOO) eval -c promptfoo/promptfooconfig.yaml --no-share --no-cache

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov
