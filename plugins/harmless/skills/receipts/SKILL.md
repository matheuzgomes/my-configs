---
name: receipts
description: Check a finished change against its design and contracts, brief the reviewer and triage the findings. Use when the last implementer slice has reported.
---

An implementer's report is a claim. The change is done when every step below is, in this order.

# Check

The standard is the approved design file (see `harmless:homework`) when there is one, otherwise the contracts you wrote.

1. Run the suite once, with the output cut to its last lines, and read `git diff --stat`.
2. **Behaviours.** For each behaviour of the standard, name the test that proves it (`file::test`). A behaviour with no test, or whose test would still pass with the behaviour broken, is a gap.
3. **Interface.** Each signature of the standard exists as written: find it with `grep`. A name, parameter or return type that differs is a gap.
4. **Files.** Every changed file is under some contract's `Files owned`. One that is not is a gap: read its diff.
5. **Proof.** When the design names a volume number or a layer rule, run what measures it and compare.

Read a file's diff only where the stat, the report or one of these steps is not what the contract asked.

# Review

Spawn one fresh reviewer: the repository's reviewer agent, else `general-purpose`, on Sonnet at low effort. Its prompt has, in this order:

1. The git base ref and the design file's path. Never the diff.
2. What the change is for, in two sentences.
3. What to look at first, in order: the design's Proof section, then the gaps that Check steps 2 to 5 left open.
4. The report: at most 250 words, one line per finding with file and line, the concrete sequence of events that goes wrong, and whether it was confirmed or is suspected.

# Triage

Accept a finding that gives a concrete sequence of events ending in a wrong result, in code this change wrote. Reject one that needs another rule broken first, that sits in code the change did not touch, or that is a preference. Tell the user each finding as accepted or rejected, with the reason in one line. Done when every finding of the report has its verdict.

# Correct

Every gap and every accepted finding goes back to the agent that wrote the slice, in one message, written as contract lines (`Interface`, `Behaviours to test`). An author above 80k tokens of context, too close to the 95k a slice may fill (see `harmless:leash`) to take a correction, does not get it: a fresh implementer does, with a contract of its own. Then run the suite once more. Review again only when a correction changed an interface.

Finish by telling the user how many behaviours have their test, the findings accepted and rejected, and what is left.
