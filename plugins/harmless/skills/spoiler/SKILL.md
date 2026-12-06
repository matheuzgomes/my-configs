---
name: spoiler
description: Write a pull request title and body the reviewer understands in two minutes. Use when creating a pull request or editing its description.
---

The reviewer reads this before the diff and decides in two minutes where to look. Spoil the diff: show it with a diagram, a table and a number, and keep a paragraph for what none of them can say. Write it in English.

Start from the change itself: `git diff <base>...HEAD --stat`, the commits, the design file (see `harmless:homework`) when there is one, and the test output and measurements that were really taken.

# Body

These parts, in this order. A repository's own pull request template wins on headings: put each part under the heading that fits it, and add `Blast radius` where the template has no place for it.

````markdown
One sentence: what changes, and for whom.

**Root cause:** the cause the diff removes, not the symptom. (fix pull requests only)

```mermaid
flowchart LR
```

## Evidence
| | Before | After |
|---|---|---|

## Review
- **Start at:** one to three files, in reading order.
- **Look hard at:** the decision or the risk you want judged.
- **Feedback wanted:** the approach, or the edge cases of a change ready to merge.

## Blast radius: <reach>, <way back>
| Touches | Danger | You would see |
|---|---|---|

Undo: how the change is taken back.

<details><summary>Changes by intent</summary>
One line per group of files that serve the same purpose.
</details>
````

The title is not part of the body: an imperative sentence that stands alone, under 70 characters.

What the parts above need:

1. **Diagram.** One, the smallest that shows the change: the flow before and after, or a sequence when the interaction between components changed. Nodes name files or components, eight at most. A change with nothing to draw takes a `diff` block. Mermaid that GitHub renders: `flowchart` or `sequenceDiagram`, every label in quotes with no `"` and no `&quot;` inside it, every node id and task name unique.
2. **Evidence.** Numbers that were measured and output of commands that ran: a before and after table, the last line of the test run, a benchmark, a screenshot for a screen. What was not measured is said: `Not measured: <what>`.
3. **Blast radius.** Reach is one of `contained` (nothing outside the module), `service`, `cross-service`, `data`. Way back is `reversible` (reverting the commit is enough) or `one-way` (a migration, data written in a new format, an event published, a contract another service already consumes). At most four rows, each from evidence: the callers of the public names that changed, the routes, schemas, indexes, queues and environment variables the diff touches. `Danger` is the worst realistic failure stated as a fact, what breaks and for whom; `none: <why>` is a valid row. `You would see` is the metric, log or alert that would show it. With a design file, start from its `Beyond the request` section. Add `> [!CAUTION]` only for `one-way` or `data`.
4. **Quality gates.** When the `gh pr create` guard asks for its block, paste it last, as the trace gives it.

# Budget

Prose outside the diagram, the tables, the collapsed block and the gates block: at most 150 words for a pull request under 200 changed lines, 300 above. Count with `wc -w`. Cut first what the diff already shows, then the story of how the change got here.

# Publish

Write the body to a file and pass it with `--body-file`. Create or edit the pull request on the user's order; without one, show the body. When the diff changes during review, the body changes with it.
