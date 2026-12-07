PYTHON ?= python3
export PYTHONDONTWRITEBYTECODE := 1

.PHONY: reports check
reports:
	$(PYTHON) scripts/build.py
	$(PYTHON) scripts/check.py

check:
	$(PYTHON) scripts/check.py
