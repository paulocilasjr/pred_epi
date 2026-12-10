PYTHON ?= python
.PHONY: doctor configure bootstrap build up smoke test status down sandbox-check backup
doctor:
	$(PYTHON) scripts/doctor.py
configure:
	$(PYTHON) scripts/configure.py
bootstrap:
	$(PYTHON) scripts/bootstrap.py
build:
	$(PYTHON) scripts/deploy.py build
up:
	$(PYTHON) scripts/deploy.py up
smoke:
	$(PYTHON) scripts/smoke.py
test:
	$(PYTHON) scripts/deploy.py test
status:
	$(PYTHON) scripts/status.py
down:
	$(PYTHON) scripts/deploy.py down
sandbox-check:
	docker compose -f compose.yaml -f compose.predictors.yaml run --rm worker-bepipred3 python -m app.jobs.sandbox selftest
backup:
	$(PYTHON) scripts/backup.py backup $(DIR)
