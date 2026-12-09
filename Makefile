PY ?= python

.PHONY: install test test-slow

install:
	$(PY) -m pip install -e ".[dev]"

# The 1,000-seed entailment sweep is excluded here; run it with `make test-slow` (CI, eval).
test:
	$(PY) -m ruff check .
	$(PY) -m pytest -m "not slow"

test-slow:
	$(PY) -m pytest -m slow
