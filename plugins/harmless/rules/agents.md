# Explore agents

Explore through a subagent whenever the answer needs a search across the repository or more than three files read. This is a standing order to spawn it. Reading one file whose path is known stays in the main chat.

Every Agent call with `subagent_type: Explore` passes `model` and `effort` explicitly, in every project:

| Exploration | model | effort |
|---|---|---|
| Pure locate: find files, routes, callers, list occurrences | haiku | low |
| Trace a flow, gather conventions or patterns to copy | sonnet | medium |
| The conclusion becomes a decision: SQL semantics, how auth treats each token, rule equivalence | sonnet | high |

Never run Explore on Opus. The Explore only reads and summarizes; the main chat keeps the judgment.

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
