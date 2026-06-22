.PHONY: run test lint

run:
	uvicorn app.main:app --reload --port $${PORT:-8000}

test:
	pytest

lint:
	ruff check app tests
