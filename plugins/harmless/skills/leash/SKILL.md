---
name: leash
description: Cuts a change into implementer slices and writes each slice's contract, the whole prompt its implementer receives. Use before spawning an implementer subagent, whether the change comes from an approved design file or straight from the request.
---

# Cut

A slice is what one implementer finishes inside 95k tokens of context; the margin above 80k is kept for one round of corrections (see `harmless:receipts`). What fills the context is what the agent reads and what it writes back, so a file the slice rewrites counts twice.

- A slice carries a behaviour from its interface to its test. A slice that is only a layer, with nothing a test can check on its own, is not a slice.
- A slice owns at most three source files and their tests, and reads at most 1,500 lines to do its work, counting each file it rewrites twice. An abstract interface and the one class that implements it count as one source file. Count the lines with `wc -l` before you cut.
- A change that fits one slice stays one slice: every extra slice reads the repository again.
- Slices with disjoint files start in the same message.
- A slice that calls another slice's code joins it into one slice when the two together stay within the limits above: each link of a chain adds a hand-off and a fresh read of the repository. A dependent slice too large to join starts after the slice it calls, unless the contract fixes every name they share.
- When an approved design file exists (see `harmless:homework`), cut from it: copy its Interface entries into the contracts as written, and give every one of its behaviours to exactly one slice.
- When the cut gives three or more slices and no approved design exists, say so to the user in one line before spawning: the change could be designed first with `/harmless:homework`. Then spawn as planned; only the user starts that skill.

# Contract

The contract is the implementer's whole prompt: the implementer knows nothing the contract does not say. It has these eight parts, under these headings, in this order.

1. `## Read first`: the repository's `AGENTS.md` and the skills it names, the `harmless:bonsai` skill, then each file to read with its line range. Close with "Read nothing else."
2. `## Problem`: two sentences, what is wrong or missing and why it matters.
3. `## Files owned`: every path the slice may create or change.
4. `## Rules`: the repository's conventions the slice must meet, always with this one: annotate every parameter, return value and attribute, and every local variable whose type neither the type checker nor a reader sees at a glance from the value assigned to it. And this one: past 95k tokens of context on Haiku (250k on other models) a hook denies every tool call, so read only the line ranges under `Read first`.
5. `## Interface`: under `Produces`, the signature of each public name the slice adds or alters, with its module path; under `Consumes`, the signature of each name it uses from another slice. Each signature already passes the repository's lint rules as written: check it against them before you send the contract.
6. `## Behaviours to test`: one line per behaviour, `given, when, then`. One test per line. A line that decides nothing ("handle edge cases", "validate the input") is not a behaviour: name the case and its result.
7. `## Commands`: the test command for the slice's own test files and the lint command, each wrapped in `bash -c '...'` so variables split the same in every shell, and each with its output cut to the last lines (`| tail -15`).
8. `## Report`: one line each and nothing else: the files changed, the last line of the test and lint output, the Reached, Reused and Not built lines `harmless:bonsai` ends with, and what is left. The orchestrator reads it in its own context, so it tells no story of how the work went.

A contract is done when every name it uses is either under its `Interface` or in a file under `Read first`, every path it changes is under `Files owned`, every behaviour line names its case and its result, and each command runs as written from the repository root. The cut is done when every behaviour sits in exactly one contract: the design file's behaviours when there is one, otherwise those of the request.
