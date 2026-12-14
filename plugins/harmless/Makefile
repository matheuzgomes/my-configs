.PHONY: test evals gitleaks-check replay stats

test:
	uv run -q --no-project --python 3.14 --with pytest --with hypothesis python -m pytest -q -p no:cacheprovider tests

# Runs the behaviour evals in evals/ against Claude, one case at a time with a progress bar: paid, local, on demand. Not part of CI.
# EVAL_BUDGET_USD=5 caps the agent runs; EVAL_CASE='homework-*' runs only the matching cases.
evals:
	bash scripts/evals.sh

# Checks hooks/guardlib/gitleaks.toml against the pinned gitleaks release. Runs in CI.
gitleaks-check:
	bash scripts/gitleaks-check.sh

# Prints what the guards would flag in the Bash commands of your local transcripts. Local only.
replay:
	cd hooks && python3 -m guardlib.replay

# Summarises the last DAYS days of your local transcripts and quality-gates logs as Markdown. Local only.
DAYS ?= 7
stats:
	uv run -q --no-project --python 3.14 python scripts/stats.py --days $(DAYS)
