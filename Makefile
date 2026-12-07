PYTHON ?= python
.PHONY: doctor configure bootstrap build up smoke test status down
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
