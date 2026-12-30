PYTHON ?= python3
PIP ?= $(PYTHON) -m pip
IMAGE ?= rag-citations-platform:local
PORT ?= 8080
export PYTHONPATH := src$(if $(PYTHONPATH),:$(PYTHONPATH),)

.PHONY: install test eval leak run docker-build smoke mcp

install:
	$(PIP) install -r requirements.txt
	$(PIP) install -e . || $(PIP) install .

test:
	$(PYTHON) -m pytest -v tests

eval:
	$(PYTHON) eval/run_eval.py --json-out eval-report.json

leak:
	$(PYTHON) eval/leak_suite.py --max-leaks 0 --json-out leak-report.json

run:
	$(PYTHON) -m uvicorn rag_platform.api:app --host 0.0.0.0 --port $(PORT)

mcp:
	$(PYTHON) -m rag_platform.mcp_server

docker-build:
	docker build -t $(IMAGE) .

smoke:
	$(PYTHON) -c "from fastapi.testclient import TestClient; from rag_platform.api import app; c = TestClient(app); h = c.get('/healthz'); assert h.status_code == 200, h.text; body = h.json(); assert body['status'] == 'ok'; assert body['indexed_documents'] >= 12; assert body['fail_closed'] is True; denied = c.post('/v1/answer', json={'query': 'How does a PodDisruptionBudget interact with kubectl drain during GPU node maintenance?'}); assert denied.status_code == 403, denied.text; a = c.post('/v1/answer', json={'query': 'How does a PodDisruptionBudget interact with kubectl drain during GPU node maintenance?', 'caller_roles': ['public']}); assert a.status_code == 200, a.text; payload = a.json(); assert payload['grounded'] is True; assert payload['citations']; print('healthz', body); print('answer_citations', len(payload['citations']))"
