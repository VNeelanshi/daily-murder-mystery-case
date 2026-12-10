PY ?= python

DAYS ?= 30
PORT ?= 8000
GEN_ARGS ?=
EVAL_ARGS ?=

.PHONY: install test test-slow gen serve eval

install:
	$(PY) -m pip install -e ".[dev]"

# The 1,000-seed entailment sweep is excluded here; run it with `make test-slow` (CI, eval).
test:
	$(PY) -m ruff check .
	$(PY) -m pytest -m "not slow"

test-slow:
	$(PY) -m pytest -m slow

# Static player at http://localhost:$(PORT)/ (add --bind 0.0.0.0 to reach it from a phone).
serve:
	$(PY) -m http.server $(PORT) --directory site

# Fills only dates that do not have a case file yet. GEN_ARGS=--llm writes stories with an LLM.
gen:
	$(PY) -m dailycase.generate --days $(DAYS) $(GEN_ARGS)

# Writes metrics.json and the README results table. Default 100 seeds; see scripts/eval.py.
eval:
	$(PY) scripts/eval.py $(EVAL_ARGS)
