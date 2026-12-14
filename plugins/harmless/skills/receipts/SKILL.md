---
name: receipts
description: Checks a finished change against its design file or contracts, briefs a fresh reviewer, triages the findings and routes each correction. Use when the last implementer slice has reported.
---

An implementer's report is a claim. The change is done when every step below is, in this order.

# Check

The standard is the approved design file (see `harmless:homework`) when there is one, otherwise the contracts you wrote.

1. Run the suite once, with the output cut to its last lines, and read `git diff --stat`. Each failing test is a gap.
2. **Behaviours.** For each behaviour of the standard, name the test that proves it (`file::test`). A behaviour with no test, or whose test would still pass with the behaviour broken, is a gap.
3. **Interface.** Each signature of the standard exists as written. A name, parameter or return type that differs is a gap.
4. **Files.** Every changed file is under some contract's `Files owned`. One that is not is a gap: read its diff.
5. **Measure.** When the design file names a volume number or a layer rule, run what measures it and compare. A number or rule not met is a gap.
6. **Bonsai lines.** Each implementer's report ends with the Reached, Reused and Not built lines of `harmless:bonsai`. A `Reused` path that does not hold what the change calls, a new helper that repeats one the repository already has, a place under `Reached` left unchanged without a reason that holds, and anything the diff adds that no behaviour of the standard needs and `Not built` does not explain (a parameter, option, return value or layer) are gaps.

Read a file's diff only where the stat, the report or one of these steps is not what the contract asked.

# Review

Spawn one fresh reviewer: the repository's reviewer agent, else `general-purpose`, on Sonnet at low effort. Its prompt has, in this order:

1. The git base ref and the design file's path. Never the diff.
2. What the change is for, in two sentences.
3. What to look at first, in order: the design's Proof section, then the gaps that Check steps 2 to 6 left open.
4. The report: one line per finding and nothing around them, each with file and line, the concrete sequence of events that goes wrong (for a design finding, its evidence: the files a change to one decision would edit, or what each caller would do if the module were deleted), and whether it was confirmed or is suspected.

# Triage

Accept a finding that gives a concrete sequence of events ending in a wrong result, in code this change wrote. Accept a design finding on that code when you confirm its evidence by reading the code: the decision sits in the files it names, or the callers of the module would lose nothing if it were deleted. Reject one that needs another rule broken first, that sits in code the change did not touch, or that is a preference; a design finding whose evidence you cannot confirm is a preference. Tell the user each finding as accepted or rejected, with the reason in one line. Done when every finding of the report has its verdict.

# Correct

Route each gap and each accepted finding:

- A correction of at most 20 source lines in one file: make it yourself.
- A larger one goes back to the implementer that wrote the slice, in one message, written as contract lines (`Interface`, `Behaviours to test`). An implementer above 80k tokens of context, too close to the 95k a slice may fill (see `harmless:leash`), does not get it: a fresh implementer does, with a contract of its own.

Then run the suite again and repeat Check steps 2 to 6 on what the corrections touched. Review again when a correction changed an interface, or when the repository's stop gate asks for a review of the corrected files, and at most twice in all. Done when the suite passes and every gap and accepted finding is closed, or is named to the user as left open.

# Document

When `harmless:homework` left a productdoc document (`.scratch/productdoc/<topic>/`), have it turned into the review the user reads before the pull request by the writer of `${CLAUDE_SKILL_DIR}/../homework/productdoc.md`, with the contract it gives. You decide what changes; the contract carries it as given:

- Each phase's commits from `git log` and its base: the previous phase's last commit, or the commit the branch started from for the first phase. While the work is uncommitted (commits are the developer's to make), the phase is `Pronta, sem commit.`, `WORKTREE` stands for its head, its links point at `HEAD` and its `changes` card is empty.
- Each behaviour and decision of the design file with its status and the test Check step 2 named for it, or the command that showed it.
- What the build added outside the design and why, the proof the build ran with what each printed, and the review findings with their verdicts.

The writer replaces each `proposto` block with the real diff (`productdoc.sh snippet <base>..<head> <path>`), pins every `[[…]]` link to the phase's commit, ends each finished phase with its `changes` card, and writes the review page after the last page, as `productdoc.md` describes under Pages. When it reports, run `${CLAUDE_SKILL_DIR}/../../scripts/productdoc.sh check <dir>`, then reuse the running viewer (`productdoc.sh list`) or serve it again. A commit made after the document was written, such as the one the developer orders for the review's corrections, makes the pages it touches stale: before the pull request, bring each such phase's status line, links and `changes` card in line with `git log` and `git status`, and run `check` again. Done when check prints `ok`, each phase's status and card match `git log` and `git status`, and the review page has a row for every behaviour and decision of the design file.

Finish by telling the user how many behaviours have their test, the findings accepted and rejected, what is left, and the viewer's URL when there is a document.
