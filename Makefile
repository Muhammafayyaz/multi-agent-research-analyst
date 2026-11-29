.PHONY: install test lint run-api run-app docker-build docker-up docker-down docker-logs

PYTHON ?= python
PIP ?= $(PYTHON) -m pip

install:
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt

test:
	$(PYTHON) -m pytest tests/ -v --cov=src --cov=api --cov-report=term-missing

lint:
	$(PYTHON) -m ruff check src api app tests
	$(PYTHON) -m ruff format --check src api app tests

run-api:
	$(PYTHON) -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload

run-app:
	$(PYTHON) -m streamlit run app/streamlit_app.py

docker-build:
	docker compose -f docker/docker-compose.yml build

docker-up:
	docker compose -f docker/docker-compose.yml up -d --build

docker-down:
	docker compose -f docker/docker-compose.yml down

docker-logs:
	docker compose -f docker/docker-compose.yml logs -f
