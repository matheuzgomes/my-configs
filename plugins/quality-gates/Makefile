.PHONY: test lint properties volume mutate-baseline mutate-check

# The dryer pin comes from quality_gates/tools.py, so the tests import the same dryer the plugin runs.
DRYER_SOURCE := $(shell sed -n 's/^DRYER = "\(.*\)"$$/\1/p' quality_gates/tools.py)
LANGUAGE_PACK := $(shell sed -n 's/^LANGUAGE_PACK = "\(.*\)"$$/\1/p' quality_gates/tools.py)
TEST_WITH := --with pytest --with pyyaml --with hypothesis --with pytest-cov --with "$(DRYER_SOURCE)" --with "$(LANGUAGE_PACK)"
PYTEST := uv run -q --no-project --python 3.14 $(TEST_WITH) python -m pytest -q -p no:cacheprovider

# The default suite: volume is deselected by tests/conftest.py.
test:
	$(PYTEST) tests

# Lint and cognitive complexity (at most 8 per function), the same commands the plugin's rules name.
lint:
	uvx ruff@0.17.6 check --config config/ruff.toml quality_gates hook.py tests scripts
	uvx complexipy@9.0.0 quality_gates hook.py scripts --max-complexity-allowed 8 -f

# Hypothesis properties of the comparators, the changed-line diff and the comment gate.
properties:
	$(PYTEST) tests/test_properties.py

# 3,000-file benchmark: under 30 s and 200 MB peak RSS per hook process. Deselected from the default run.
volume:
	uv run -q --no-project --python 3.14 $(TEST_WITH) python -m pytest -q -s -p no:cacheprovider -m volume tests/test_volume.py

# Mutation testing with mutmut, pinned; its settings are [tool.mutmut] in pyproject.toml. mutmut copies quality_gates/
# into mutants/ with every mutant built in, runs the suite once to learn which tests reach each function, then forks one
# child per mutant that runs only those tests. A later run re-runs only the functions whose code changed. Every status
# but killed counts against the score: survived, timeout, no tests and suspicious alike. Lowest CPU and I/O priority.
# PYTEST_ADDOPTS is dropped so mutant runs never write the junit report a Claude Code session reads.
LOW_PRIORITY := nice -n 19 $(shell command -v ionice >/dev/null 2>&1 && echo ionice -c 3)
MUTMUT := env -u PYTEST_ADDOPTS $(LOW_PRIORITY) uv run -q --no-project --python 3.14 --with mutmut==3.10.0 $(TEST_WITH) mutmut
# MUTANTS narrows a run to the mutant names or globs it lists, e.g. MUTANTS="quality_gates.hooks*"; empty runs every mutant.
# A mutant killed on timeout or on Ctrl-C leaves the pool workers it forked blocked for good, with mutants/ as their
# working directory and mutmut in their command line: every such process still there once mutmut returns is killed.
# The shell traps INT so an interrupted run still reaches the sweep; mutmut itself gets the signal as usual.
MUTANTS ?=
define MUTMUT_RUN
trap true INT; $(MUTMUT) run $(MUTANTS); status=$$?; for task in /proc/[0-9]*; do [ "$$(readlink $$task/cwd 2>/dev/null)" = "$(CURDIR)/mutants" ] && grep -qa mutmut $$task/cmdline 2>/dev/null && kill -KILL $${task#/proc/}; done; exit $$status
endef
define MUTMUT_RESULTS
mkdir -p .metrics && $(MUTMUT) results --all true > .metrics/mutmut-results.txt
endef

# Rebuilds mutation-baseline.json from a fresh run over every mutant.
mutate-baseline:
	rm -rf mutants
	$(MUTMUT_RUN)
	$(MUTMUT_RESULTS)
	python3 scripts/mutation_baseline.py

# Ratchet: re-runs the mutants of changed functions (mutants/ keeps the other results), then --check enforces: every
# baseline module has results, every result module has a baseline, each module's score is at or above its baseline, and
# the total is at or above the 62 percent floor.
mutate-check:
	$(MUTMUT_RUN)
	$(MUTMUT_RESULTS)
	python3 scripts/mutation_baseline.py --check
