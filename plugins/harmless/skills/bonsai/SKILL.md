---
name: bonsai
description: Writes the smallest complete change in any language - reads before writing, lists every place the change must reach, reuses what the repository already has, adds nothing the task did not ask for, and keeps the checks that protect data. Use before writing or changing code, in the main chat or in an implementer slice, and when reviewing a change for over-building or for its design.
---

# The smallest complete change

Lazy about the solution, never about reading.

## 1. Read before you write

Read the code the change touches and its tests. Then list every place the change must reach: callers, tests and fixtures, configuration and the deploy values of every environment, exports, and the docs that describe the behaviour. Search the repository for the names, keys and literal values the change adds or alters; the file the request names is rarely the only one.

Done when the list holds a path for each place.

## 2. Take the first rung that fully works

1. **Does it need to exist?** Skip what the task did not ask for, and name it under Not built.
2. **Already in this repository?** A helper, client, type or the pattern its neighbour follows: call it. Search before you write any helper.
3. **Standard library or platform?** Use it.
4. **An installed dependency?** Use it. Never add a dependency for a few lines.
5. **Otherwise** the least code that works, shaped like its neighbours.

Done when each new function or type can name the rung it stopped at.

## 3. Add nothing the task did not ask for

- No parameter, flag, option, setting, default, return value or "for later" code that no caller needs now.
- No check on a value your own code produced; check outside input once, where it enters.
- An interface, protocol, abstract base or injected dependency needs two implementations, and a test double counts as one. With one, call the concrete thing: one adapter is indirection, two make a seam.
- A new function, class or module earns its name by hiding work its callers would repeat. Picture it deleted and its callers calling what it wraps: if nothing gets harder for them, it only forwards, renames, or has an interface as complex as what it wraps. Inline it.
- Merge repeated code only when one shared version reads more simply than the copies. Keep the copies when sharing would need a flag that picks the branch or a long parameter list, would tie a synchronous function to its asynchronous twin, would join equality or hashing through a base class, or would make separate packages import each other.
- Subtract before you add. When reshaping the existing flow would hold the new requirement, reshape it instead of bolting a special case or flag onto its edge.

## 4. Never cut

Small never removes:

- outside input parsed and checked where it enters, and a bad record that fails saying which one and why;
- a batch that either completes or says what it saved;
- money in a decimal type, times with a zone, text read and written with an explicit encoding;
- error handling that prevents data loss, security checks, and writes that stay correct when repeated;
- anything the task asked for, in every place step 1 listed.

## 5. When the same gate blocks twice

When two fixes that share one premise fail the same gate, write that premise in one sentence and drop it. Start no third fix before that.

## Report

End the reply with three lines:

- Reached: the places from step 1 you changed, and why any one stayed untouched.
- Reused: `path:line` of each existing piece you called, or `none`.
- Not built: what you left out on purpose and why, or `none`.

## Design vocabulary

Use these names when you shape an interface and when you review one. Each is a problem to remove.

- **Information leakage.** One design decision (a format, an ordering, a protocol detail, a status value) is known by two modules, so changing it means editing both.
- **Temporal decomposition.** Code is split by the order things happen (read, then transform, then save) instead of by the knowledge each part hides, so the same knowledge spreads across the steps.
- **Conjoined methods.** Two functions cannot be understood without reading each other: shared hidden assumptions, an order they must be called in, a flag one sets for the other.
- **Vague names.** A name says what a thing means in the domain or what it is for, not how it works. `data`, `info`, `handle`, `process`, `manager`, `helper` and `util`, and names that lie about what the code does, are problems.
- **Illegal states.** A type that can hold combinations the domain forbids: two optional fields that must be set together, a status beside a nullable date that depends on it, a boolean pair with one invalid combination. Prefer a type that cannot hold them.
- **Leaky boundaries.** Outside input (request bodies, messages, files, environment, database rows) reaches inner code unparsed, or inner code validates it again. Parse it into domain types at the edge.
- **Shared mutable state.** A global, class attribute or cache written from more than one place, with no single owner of the writes.
