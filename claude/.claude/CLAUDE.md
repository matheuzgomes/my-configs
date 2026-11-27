# Explore agents

Every Agent call with `subagent_type: Explore` passes `model` and `effort` explicitly, in every project:

| Exploration | model | effort |
|---|---|---|
| Pure locate: find files, routes, callers, list occurrences | haiku | low |
| Trace a flow, gather conventions or patterns to copy | sonnet | medium |
| The conclusion becomes a decision: SQL semantics, how auth treats each token, rule equivalence | sonnet | high |

Never run Explore on Opus. The Explore only reads and summarizes; the main chat keeps the judgment.

# Working preferences

- Chat replies are in Brazilian Portuguese. Code, identifiers, commit messages and PR text are in English.
- Before you edit a file or run a command that changes anything, state the cause and the planned change.
- Commit and push only on the developer's explicit order. Each commit and each push needs its own order; an earlier order does not cover a follow-up change.
- Never add `Co-Authored-By` trailers or any AI attribution to commits or PRs.
- Never skip git hooks: no `--no-verify`, no `git commit -n`, no pre-commit `SKIP=`. When a hook fails, fix the cause.
- Branch names are in English, with a Conventional Commits type prefix (`fix/...`, `feat/...`).
- No comments in Python code. Docstrings and comments in config files are fine.
- Scripts and database queries are written in Python (pymongo for Mongo), never JavaScript or mongosh.
- Mermaid: no `"` and no `&quot;` inside a quoted node label.
- Production is never a target of any command, test or probe, read-only ones included. Verify the target before running.
- When reporting progress, say what the round is (planned step or correction) and what is left.
