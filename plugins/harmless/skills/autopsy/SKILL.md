---
name: autopsy
description: Investigate an incident or a slow or failing behaviour from its raw evidence, and bring ranked solutions before any fix is written.
disable-model-invocation: true
argument-hint: [the symptom, report, trace link or alert]
---

Find the cause of this and bring the ways to fix it: $ARGUMENTS

The findings are a file, `.scratch/incident/<topic>.md`. Write to it as you go and leave it uncommitted. No fix is written until the user picks one.

Every command against production follows the production rule in the harmless Working rules. A read you cannot run (no access, no credentials) goes in the file as the exact command for the user to run, with what its output would settle. Quote outputs with secrets and personal data replaced by `<REDACTED>`.

1. **Evidence.** Start from the rawest material, never from a summary, including any summary in the request: the traces and their spans, the logs around the timestamps, the metrics as percentiles per time bucket (p50, p95, max), the database's own view (`pg_stat_activity`, lock waits, slow-query log, connection pool usage), the deploys and config changes in the window. Then the code: find the repository and the commit each service runs (the version tag in telemetry, the deployed image) and read the code at that commit. When the commit telemetry names is not the code that runs, say so and find the one that is. Finding facts is your job: ask the user nothing a query or a file can answer. Done when each fact is in the file with its source: a trace or span id, a query and its output, or a path and line at a named commit.
2. **Timeline.** Lay out one failing request hop by hop, with the time spent at each hop and in the gaps between hops. Name the origin, where the time or the error is first created, and each carrier that only passed it on (a timeout that became a 503, a retry that repeated the work). Done when every millisecond of the request sits on a hop or a gap, and the origin has its evidence.
3. **Impact.** How many requests, messages or users, over what window, and whether it is still happening. Then the side effects: redeliveries, backlog, wasted work, data left half-written. Done when each figure has the query that produced it.
4. **Hypotheses.** Three to five causes for the origin, ranked, each falsifiable: "if X is the cause, then Y will show Z". Show the ranked list to the user before testing; continue with your ranking if no answer comes.
5. **Proof.** Settle the hypotheses one variable at a time, with the cheapest evidence that separates them: a read-only production query (pool wait against latency at the spike times, lock waits, the plan from `EXPLAIN` without `ANALYZE`), a correlation across time buckets, or a red loop in staging or locally (a failing test, a concurrency harness that reproduces the latency, `EXPLAIN ANALYZE` on a copy of the data). Done when one hypothesis stands on evidence that would have looked different under each of the others. When none can be settled, write what was tried and what access would settle it, and mark the cause unproven.
6. **Solutions.** Three kinds: mitigation (contains the impact now and is easy to undo), fix (removes the cause), prevention (makes the next one visible or impossible: an alert, a timeout budget across the hops, a test). Give each its cost, its risk, how it is undone, and the measurement that will show it worked: the number from step 5 and the value it must reach. Recommend one of each kind and say why the others lost. Done when each recommended solution names its measurement.

The file has these headings, in this order: Summary (five lines: what happened, the origin, the impact, the cause and how sure, the recommendation), Timeline, Impact, Evidence, Hypotheses (each with its verdict), Solutions, Open questions (reads that need access, and who has it). At most 900 words; link evidence rather than paste it.

Finish by giving the user the file's path and the Summary, and stop there. The solution the user picks goes to `/harmless:homework` as its task.
