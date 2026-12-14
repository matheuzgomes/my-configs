# The productdoc document

The design file is written for agents; the user reads a productdoc document: a directory of Markdown pages that a local viewer renders with diagrams, code and links into the repository. It restates the design file and adds nothing to it. Write it in the user's chat language; Portuguese text follows `harmless:dubbing`. Code stays exactly as the repository has it.

## Running the viewer

Run productdoc only through the wrapper, `${CLAUDE_SKILL_DIR}/../../scripts/productdoc.sh` (Node 22 or later, Python 3.10 or later): it runs a pinned copy with telemetry off, so nothing leaves the machine. A hook denies any other way of running productdoc.

- `productdoc.sh snippet <rev> <path> <start> <end> [<highlight>]` prints a code fence copied from git with its title and link list, ready to paste; `productdoc.sh snippet <base>..<head> <path>` prints a diff fence. Use `WORKTREE` in place of a sha for code not committed yet.
- `productdoc.sh check <dir>` is the done check: it runs `validate`, compares every code fence with the file it names, opens every `[[…]]` link, checks the pages' structure, and runs every state of every `flow` block in a headless Chromium. It prints `ok: …` and exits 0, or prints one `<page>:<line>: <message>` per problem and exits 1.
- `productdoc.sh list` shows the running viewers. When one already serves `<dir>`, reuse its URL.
- Otherwise run `productdoc.sh serve <dir> --root <repository root>` in the background; it prints the URL. Open it in the user's browser (on WSL: `explorer.exe "<url>"`; elsewhere `xdg-open` or `open`). The page reloads when a file changes: never restart the viewer for an edit.
- The user can highlight text and leave comments, then press Copy comments: a numbered Markdown list, each with its page and quoted text. Treat a pasted list as review of the document and of the design file.

## Where it lives

`.scratch/productdoc/<topic>/`, beside the design file `.scratch/design/<topic>.md`. Never commit it, never write it under `.diffmap/`, and never share it.

```text
.scratch/productdoc/<topic>/
  README.md            cover; its first # heading is the document's title
  01-<slug>.md         one page per phase; the number sets the order, the slug is the URL
  02-<slug>.md
  03-<slug>.md         risks and proof
```

Link pages with relative links, such as `[Fase 1: Fixar o update_email](01-fixar-update-email.md)`.

## The writer

You decide what the document says; a fresh Haiku (`general-purpose`, model `haiku`) writes the pages. Writing them in the main chat costs about ten times more, because every snippet and every `check` rereads the whole conversation. The writer's whole prompt is a contract with these headings, in this order:

1. `## Read first`: this file and `harmless:dubbing` (for a Portuguese document) by absolute path, the design file, and the git commands that show the change (`git log --oneline <base>..<head>`, `git diff <base> <head> -- <paths>`). Close with "Read nothing else."
2. `## Problem`: two sentences: which document, and whether the user reads it to approve the design or before the pull request.
3. `## Files owned`: every page path; for each phase page, its title and its commits and base, or that it is uncommitted or planned.
4. `## Rules`: the document's language; every code fence comes from `productdoc.sh snippet`, given by absolute path and run from the repository root; never start the viewer; and everything already decided, to be written as given and not judged again. After the build that is each behaviour's and decision's status with the test that proves it, what the build added outside the design and why, the proof the build ran with what each printed, and the review findings with their verdicts.
5. `## Behaviours to test`: `productdoc.sh check <dir>` prints `ok`; on the review page, each Prova link opens the lines of that behaviour's test and nothing more.
6. `## Commands`: the `check` command, wrapped in `bash -c '...'`, with its output cut to the last lines (`| tail -15`).
7. `## Report`: one line each: the files written, the last line of `check`, what is left.

When the writer reports, run `check` yourself and read the cover: each number and decision on it matches the design file. A later change goes to the pages the same way: edit them yourself when it touches at most 20 lines of one page, otherwise send it to the writer in one message.

## Pages

Titles have 2 to 5 plain words. Keep each page to about one screen: a diagram, a table or code replaces each paragraph it can. No emoji anywhere, phase status included.

- **Cover (`README.md`).** The problem with its measured numbers; the change as one `services diff` or `mermaid diff`; where the change lands (a table of files and lines when there are several); each decision with its answer and the evidence behind it; then a bulleted list of the pages, one sentence each.
- **One page per phase.** A phase is one commit: one slice or a group of slices that ship together. Title `# Fase N: <title>`, and right under it one status line: `Planejada.`, `Em andamento.`, `Pronta, sem commit.`, or `Feita no commit <sha>.` (`Feita nos commits <a> e <b>.`). Then the problem this phase solves and why it comes now, how the code works today and what changes, the code (see below), and a `## Objetivos da fase` list (the heading in the user's language): the design's behaviours that this phase delivers, each as what the caller does and sees. A finished phase ends with its `changes` card.
- **Last page: risks and proof.** The design's Beyond the request as a table (risk, what happens), the rejected alternatives side by side in one table (where it lives, what it gains, what it costs), Out of scope as a list, and the Proof commands in a `sh` block with what each must print.
- **Review page, written by `harmless:receipts` after the build.** It goes after the last page, titled in the user's language (`# Revisão`), and the cover lists it. First a table of the proof the build ran (the test suite, each end-to-end command) with what each printed. Then, per phase, a table `| # | Item | Situação | Prova |` with one row per behaviour of that phase, numbered as in the design file: the item in a few words; `Feito`, `Feito, mudou: <how>` or `Não feito: <why>`; and the test that proves it as a link to its line, or the end-to-end command that showed it. Then the same table for the decisions, a list of what the build added outside the design and why, and the review findings with their verdict and reason (`Nenhum achado.` when the review found none). Headings, column names and statuses go in the user's language; the Portuguese ones above are for a Portuguese reader. Every behaviour and decision of the design has its row.

## Code

Show only code that exists or that the design file's Interface defines. Never invent a name, a variable or a result, and never write pseudocode.

Never type or paste code by hand: every fence of code comes from `productdoc.sh snippet`, and `check` compares it with the file.

- **Existing code.** `productdoc.sh snippet <sha> <path> <start> <end> [<highlight>]` prints the whole function in a fence titled with the repo path, the sha and the lines, such as ```` ```python [src/frameworks/firebase_account_manager.py em aff4a4c2, linhas 282 a 308] {11,15} ````, followed by its link. `{11,15}` highlights lines counted inside the fence. Find the lines with `git show <sha>:<path> | nl -ba`. Explain lines with notes after the code: `# [!note L11 get_user_by_email] text` underlines that name on line 11, `# [!note L4-L6] text` marks a range; notes may not overlap; `check` ignores them.
- **A change.** `productdoc.sh snippet <base>..<head> <path>` prints a `diff:<path> [<base>..<head>]` fence with the real hunks and one link per hunk. Before the commit, use `WORKTREE` as the head.
- **Code not written yet.** Mark it `proposto` in the fence title, with the signatures exactly as the design's Interface gives them. `check` skips it.
- **Commands and diagrams.** `sh`, `bash` and `console` fences and the diagram fences need no source. Any other fence without a source title and without `proposto` fails `check`.
- **Links.** Keep the link list `snippet` prints under each block, adding one line for each further line the change touches, each saying what it opens: `[[<sha>:<path>#L297]]` opens that line in that commit, as a diff when the commit changed the file. A link to a whole file is `[[<sha>:<path>]]`; `[[<path>#L5]]` without a sha opens the working tree. In Python, link line ranges; `[[path#symbol]]` resolves only TypeScript and JavaScript.

## Diagrams

Pick the view by what the reader must follow:

- **`services`**: one message crossing up to 5 services, with the state each step changes. Use it when a part keeps state, runs at the same time as another, or fans out.
- **`mermaid`**: a `flowchart` for which parts exist and the paths between them; a `sequenceDiagram` for messages when state does not matter.
- **`callstack`**: one path through several real functions. Each row is a real call written as the code writes it and linked to its line; when a row would need a name the code does not have, use a code block instead.

Add `diff` after `services` or `mermaid` to draw before and after in one diagram: a line starting with `-` exists only before, `+` only after, a space in both. Title any block with `[Title]` after the fence name.

````md
```services diff
 service App "App"
 service Loop "Event loop (uvicorn)"
   state ocupado = livre
 service Firebase "Firebase Auth"
 start "O Firebase trava durante um cadastro"
   > One line that sums up the whole diagram.
 step "O app pede o cadastro"
   App -> Loop: POST /insured
-step "A chamada síncrona ocupa o loop"
-  Loop -> Firebase: get_user_by_email(email)
-  Loop.ocupado = esperando o Firebase, até 240 s
+step "A chamada vai para uma thread"
+  Loop -> Firebase: to_thread(get_user_by_email, email)
```
````

- `service Id "Label"` declares a service; `[[<sha>:<path>#L1-L9]]` after the label links it. Under it, `state key = value` holds one current value. A `table key` with an indented `| col | col |` header holds rows (`Svc.key[row].col = v` changes a cell, `Svc.key += | … |` adds a row, `Svc.key -= row` removes one).
- `start "caption"` comes before the first step, with a `>` line summing up the process. Each `step "caption"` holds messages (`A -> B: payload`) and state updates (`B.key = value`).

````md
```mermaid diff [Fluxo do cadastro]
 flowchart TD
-    A[execute] -->|email| B[safe_get_user_by_email]
+    A[execute] -->|email| T[asyncio.to_thread]
+    T --> B[safe_get_user_by_email]
     %% ref node:A [[<sha>:src/use_cases/create_insured.py#L51-L78]]
```
````

`%% ref node:<id> [[…]]` links a node; `%% ref edge:<index> [[…]]` links an edge, counting from zero in the order they are declared.

````md
```callstack [CreateInsuredUseCase.execute]
 execute(input_port) [[<sha>:src/use_cases/create_insured.py#L51-L78]]
-├── self._external_account_service.safe_get_user_by_email(email)
+├── await asyncio.to_thread(self._external_account_service.safe_get_user_by_email, email)
 └── self._finalize_insured_account(external_id) [[<sha>:src/use_cases/create_insured.py#L126-L135]]
```
````

Nest rows with `├──` and `└──`, about 12 rows at most; a `#` at the end of a row explains it.

Never use `html` blocks. In a React repository, read [productdoc-screens.md](productdoc-screens.md) before showing a screen: it is the only way to use `preview` and `flow`.

## Changes card

A finished phase ends with a `changes` fence. Its first line is the commit or the `<base>..<head>` range. Then the files a reviewer reads, in order: the entry point first, then down the layers, then the tests. After an `ignore:` line come the mechanical files (lock files, snapshots, generated code). Every file the commits changed goes in one list or the other. For work not committed yet, leave the fence empty: it shows the uncommitted changes.

````md
```changes
3fbee24b..969809dd
src/frameworks/external_account/firebase_account_manager.py
src/application_domain/use_cases/create_insured.py
tests/unit/frameworks/external_account/test_firebase_account_manager.py

ignore:
uv.lock
```
````

## Done

`productdoc.sh check <dir>` prints `ok: …` and exits 0; the served URL opens; each number, decision and behaviour on the pages matches the design file.
