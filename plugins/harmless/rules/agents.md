# Explore agents

Explore through a subagent when the answer needs a sweep whose reading the main chat will not use again: a search across the repository with no known path, or many files read for one fact each. The subagent runs on a cheaper model and returns the conclusion, so the file contents stay out of the main chat's context. Read in the main chat when the paths are known, when the answer needs the exact text, or when the files are the ones about to be edited. For those sweeps, this rule is the user's standing request to spawn the Explore.

Every Agent call with `subagent_type: Explore` passes `model` and `effort` explicitly, in every project:

| Exploration | model | effort |
|---|---|---|
| Pure locate: find files, routes, callers, list occurrences | haiku | low |
| Trace a flow, gather conventions or patterns to copy | sonnet | medium |
| Audit a whole repository | sonnet | high |

Explore runs on Haiku or Sonnet only: the hook denies any other model. The Explore only reads and summarizes; the main chat keeps the judgment.

# Implementation agents

Implement through subagents every change that spans more than one file or needs more than one round of edit and test. This is a standing order to spawn them. The main chat orchestrates: it cuts the change into slices, writes each slice's contract and verifies the result. A change of at most 20 source lines in one file, test files, config, docs and read-only analysis stay in the main chat; the gates deny the main chat anything larger (quality-gates; `QUALITY_GATES_ORCHESTRATION=off` turns that gate off).

| Role | subagent_type | model | effort |
|---|---|---|---|
| Implementer, one per slice | general-purpose | haiku | low |
| Reviewer of the whole change, a fresh agent | the repository's reviewer agent, else general-purpose | sonnet | low |

- **Slices and contracts.** Before spawning an implementer, invoke the `harmless:leash` skill: it holds the cut rule and the contract every implementer prompt follows.
- **Spawn.** Slices with disjoint files start in one message. Then end the turn: the harness resumes the main chat when an agent finishes.
- **Check and review.** When the last slice reports, invoke the `harmless:receipts` skill: it holds the check against the design, the reviewer's brief, the triage of its findings and the route of each fix.
- **Unavailable model.** Stop and say which model failed.
- **Heavy runs.** A mutation run or a volume benchmark runs alone, with no agent working beside it.
