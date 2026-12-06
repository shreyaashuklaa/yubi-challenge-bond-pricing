IMAGE_NAME := bond-pricing-engine
VALUATION_DATE := 2026-12-05
PYTHON := .venv/bin/python

.PHONY: run test bench lint fmt clean

run:
	docker build -t $(IMAGE_NAME) .
	docker run --rm $(IMAGE_NAME) python -m bondengine run-samples --valuation-date $(VALUATION_DATE) --output /tmp/results.json
	docker run --rm -p 8000:8000 $(IMAGE_NAME)

test:
	PYTHONPATH=src pytest tests -v
	cd frontend && npm test

bench:
	PYTHONPATH=src python -m bondengine bench --valuation-date $(VALUATION_DATE) --output benchmarks/results.json

lint:
	python -m compileall -q src tests
	cd frontend && npm run lint && npm run build

fmt:
	@echo "Format check: verify files follow project formatting."

clean:
	rm -rf __pycache__ .pytest_cache .hypothesis results.json frontend/dist
	find src tests -name "__pycache__" -type d -exec rm -rf {} +
