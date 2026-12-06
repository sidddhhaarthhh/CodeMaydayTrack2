.PHONY: setup test demo eval-real docker-demo clean

PYTHON ?= python
DEMO_OUT ?= outputs/demo
SEED ?= 42
NUM_PLANS ?= 20

setup:
	$(PYTHON) -m pip install --no-cache-dir -r requirements.txt
	$(PYTHON) -m pip install --no-cache-dir -e . --no-deps

test:
	$(PYTHON) -m pytest -q

demo:
	$(PYTHON) -m fpaudit generate --num-plans $(NUM_PLANS) --seed $(SEED) --out $(DEMO_OUT)
	$(PYTHON) -m fpaudit validate --in $(DEMO_OUT) --out validation
	$(PYTHON) -m fpaudit build-questions --in $(DEMO_OUT) --out $(DEMO_OUT)/questions.json
	$(PYTHON) -m fpaudit evaluate --questions $(DEMO_OUT)/questions.json --adapters mock,random,majority --seed $(SEED) --out $(DEMO_OUT)/results.json
	$(PYTHON) -m fpaudit report --results $(DEMO_OUT)/results.json --findings docs/FINDINGS.md --dashboard $(DEMO_OUT)/dashboard.html

eval-real:
	$(PYTHON) -m fpaudit generate --num-plans $(NUM_PLANS) --seed $(SEED) --out $(DEMO_OUT)
	$(PYTHON) -m fpaudit validate --in $(DEMO_OUT) --out validation
	$(PYTHON) -m fpaudit build-questions --in $(DEMO_OUT) --out $(DEMO_OUT)/questions.json
	$(PYTHON) -m fpaudit evaluate --questions $(DEMO_OUT)/questions.json --adapters mock,random,majority,anthropic --seed $(SEED) --out $(DEMO_OUT)/results.json
	$(PYTHON) -m fpaudit report --results $(DEMO_OUT)/results.json --findings docs/FINDINGS.md --dashboard $(DEMO_OUT)/dashboard.html

docker-demo:
	docker build -t floorplan-egress-auditor:latest .
	docker run --rm floorplan-egress-auditor:latest make demo

clean:
	rm -rf outputs/ .pytest_cache/ build/ dist/ *.egg-info
