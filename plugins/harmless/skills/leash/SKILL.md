---
name: leash
description: Cut a change into implementer slices and write each slice's contract. Use before spawning an implementer subagent.
---

# Cut

A slice is what one implementer finishes inside 95k tokens of context; the margin above 80k is kept for one round of corrections (see `harmless:receipts`). What fills the context is what the agent reads and what it writes back, so a file the slice rewrites counts twice.

- A slice carries a behaviour from its interface to its test. A slice that is only a layer, with nothing a test can check on its own, is not a slice.
- A slice owns at most three source files and their tests, and reads at most 1,500 lines to do its work, counting each file it rewrites twice. An abstract interface and the one class that implements it count as one source file. Count the lines with `wc -l` before you cut.
- A change that fits one slice stays one slice: every extra slice reads the repository again.
- Slices with disjoint files start in the same message. A slice that calls another slice's code starts after it, unless the contract fixes every name they share.
- When an approved design file exists (see `harmless:homework`), cut from it: copy its Interface entries into the contracts as written, and give every one of its behaviours to exactly one slice.
- When the cut gives three or more slices and no approved design exists, say so to the user in one line before spawning: the change could be designed first with `/harmless:homework`. Then spawn as planned; only the user starts that skill.

# Contract

The implementer's prompt has these eight parts, under these headings, in this order. The implementer knows nothing you do not write here.

1. `## Read first`: the repository's `AGENTS.md` and the skills it names, then each file to read with its line range. Close with "Read nothing else."
2. `## Problem`: two sentences, what is wrong or missing and why it matters.
3. `## Files owned`: every path the slice may create or change.
4. `## Rules`: the repository's conventions the slice must meet, always with this one: annotate every parameter, return value and attribute, and every local variable whose type neither the type checker nor a reader sees at a glance from the value assigned to it.
5. `## Interface`: under `Produces`, the signature of each public name the slice adds or alters, with its module path; under `Consumes`, the signature of each name it uses from another slice. Each signature already passes the repository's lint rules as written (parameter count, keyword-only flags, timezone-aware datetimes): check it against them before you send the contract.
6. `## Behaviours to test`: one line per behaviour, `given, when, then`. One test per line. A line that decides nothing ("handle edge cases", "validate the input") is not a behaviour: name the case and its result.
7. `## Commands`: the test command for the slice's own test files and the lint command, each wrapped in `bash -c '...'` so variables split the same in every shell, and each with its output cut to the last lines (`| tail -15`).
8. `## Report`: at most 120 words, with the files changed, the last line of the test and lint output, and what is left.

A contract is done when a reader with only the prompt and the files it names could write the slice without asking a question. The cut is done when every behaviour of the design sits in one contract.
