---
name: sharpen
description: Deepen a prompt without widening it, then rewrite it to ask for what a top professional would do.
disable-model-invocation: true
argument-hint: [the prompt to deepen]
---

Deepen this prompt, without widening it: $ARGUMENTS

Before rewriting it, do four things:

1. Say what a top professional in this field would do here that the prompt does not ask for.
2. Name the rawest material they would start from instead of what has already been digested.
3. Name the specific methods and tools they would use.
4. Say what, other than you or me, would show the result is right.

Then rewrite the prompt to ask for exactly that. Have it ask the agent to prototype any choice an experiment can settle and recommend an option based on what it observed. Leave product or preference choices that no experiment can settle for me to make.

Done when each of the four answers is specific to this task, and the rewritten prompt asks for every one of them.
