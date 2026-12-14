---
name: grudge
description: Turns a mistake an agent made into a check that fails the next time, at the strongest level that works (structure, type, lint or gate, test, instruction). Use when an agent repeated a mistake, when the user or a reviewer corrected one, or to look for repeated mistakes in recent work.
disable-model-invocation: true
argument-hint: [the mistake, or nothing to look for the repeated ones]
---

Make this mistake fail by itself the next time: $ARGUMENTS

Assume the next author is an agent that sees only the files it opened, copies the nearest example and takes the shortest path that passes. A rule it must remember will be skipped; a check that goes red will not. An exception to a check goes in the check's config file with one line of reason, never on the offending line.

1. **Evidence.** Start from the mistake itself, never from a description of it: the diff that carried it, the reviewer's finding, the user's correction in this conversation, the review comments of the pull request (`gh pr view --comments`), the reverts in `git log`, and what the quality-gates trace says the gates let through. With no argument, read those sources and group what you find into classes. A class counts once it happened twice; one that reached production, or could have, counts at once. Done when each class has its evidence with path and line, or the commit.
2. **Owner.** Say where the fix belongs. A mistake any repository would get goes to the harness: the `quality-gates` or `harmless` plugin (a gate, a skill or a rule), in the repository the plugin comes from. A mistake of this codebase goes to this repository. Done when each class names its owner and the file the fix goes in.
3. **Level.** Fix each class at the first level of this ladder that works, and say why each level above it did not. Done when each class has its level and one line per higher level:
   1. **Structure.** Remove the possibility: one owner per piece of state, one supported way per task, an import rule that makes the wrong layer fail, one source of truth where two lists were kept in step by hand. Delete the old way and the dead code an agent would copy.
   2. **Type.** A type, enum or validated value object the type checker enforces, so the bad state cannot be written.
   3. **Lint or gate.** A rule whose message names the file, type or function to use instead, run by the same command locally and in CI. Where the pattern is already common, fail only when a change adds more.
   4. **Test.** A test that fails when the behaviour breaks and survives a change of internals.
   5. **Instruction.** A line in `AGENTS.md`, a skill or a contract, only for a judgment call no check can make. Nothing fails when an agent skips it.
4. **Prove.** Reproduce the mistake as a scratch edit, run the new check and watch it go red, then undo the scratch edit and watch it go green. Done when both runs are quoted in the reply; a check never seen red is not done.
5. **Record.** Where the repository keeps a table of its rules and what enforces each, add the rule there, and drop a rule whose mistake can no longer happen. Done when the table holds the new rule and no rule whose mistake can no longer happen, or you said the repository keeps no such table.

A fix to the quality-gates plugin goes through its own tests and lint.

Reply with one block per class: the evidence, the level chosen and why no higher one worked, the check and the command that showed it red.
