.PHONY: install install-dev test run maintain clean

install:
	python3 -m venv .venv
	.venv/bin/python -m pip install --upgrade pip setuptools wheel
	.venv/bin/python -m pip install -r requirements.txt

install-dev: install
	.venv/bin/python -m pip install -r requirements-dev.txt

test:
	.venv/bin/python -m pytest

run:
	PASTEBOX_CONFIG=pastebox.cfg .venv/bin/python -m pastebox.serve

maintain:
	PASTEBOX_CONFIG=pastebox.cfg .venv/bin/python -m pastebox.cli maintain

clean:
	find . -type d \( -name __pycache__ -o -name .pytest_cache -o -name '*.egg-info' \) -prune -exec rm -rf {} +
	rm -rf build dist .coverage coverage.xml
