.PHONY: setup test lint replay run-api

setup:
	python -m pip install -e ".[dev]"

test:
	pytest -q

lint:
	ruff check .

replay:
	sh scripts/replay.sh

run-api:
	uvicorn detector.api:app --reload
