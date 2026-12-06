.PHONY: test evals

test:
	uv run -q --no-project --python 3.14 --with pytest python -m pytest -q -p no:cacheprovider tests

# Runs the behaviour evals in evals/ against Claude: paid, local, on demand. Not part of CI.
evals:
	claude plugin eval . --scaffold --judge-model sonnet --max-cost-usd 5 --no-publish --allow-tools Edit Write
