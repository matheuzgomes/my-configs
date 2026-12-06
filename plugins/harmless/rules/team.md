
# Working rules

- Before you edit a file or run a command that changes anything, state the cause and the planned change.
- Never skip git hooks: no `--no-verify`, no `git commit -n`, no pre-commit `SKIP=`. When a hook fails, fix the cause.
- Branch names are in English, with a Conventional Commits type prefix (`fix/...`, `feat/...`).
- Mermaid: no `"` and no `&quot;` inside a quoted node label.
- Production takes read-only commands only: queries, logs, metrics, traces, `get` and `describe`. Keep each read light: a `LIMIT`, a statement timeout, a read replica when one exists. Writes, deletes, restarts, deploys, scaling, migrations, config changes, test suites and load tests run in staging. Verify the target before running; a command you cannot name as read-only waits for the developer's order.
- When reporting progress, say what the round is (planned step or correction) and what is left.
