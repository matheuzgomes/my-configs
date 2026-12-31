# Working preferences

The rules on Explore and implementer subagents, and the team working rules, come from the `harmless` plugin at session start.

- Chat replies are in Brazilian Portuguese. Code, identifiers, commit messages and PR text are in English.
- Commit and push only on the developer's explicit order. Ask for it once, when the change is finished, in one question that names every step of the delivery, never the commit alone: commit, push and pull request; or, in a repository delivered straight to `main` (`deck`, `my-configs`, `azos-ai-harness`), commit, push to `main` and make it live. A yes covers the steps the question named and nothing else. An order that names one step covers only that step.
- Make it live: in `deck`, `cargo build --release`, then `install -m755 target/release/deck ~/.local/bin/deck`; in `azos-ai-harness`, `make live`. From a worktree, bring `main` in, move the local `main` to the result (`git -C <main checkout> merge --ff-only <branch>`), then push it and make it live.
- The order to open a pull request also covers, until it is merged or closed, the commits and pushes on its branch that fix a failing check, an accepted comment or a conflict with the base. Any other change after a delivery needs a new order.
- An order covers only those steps. Make the fixes a review already accepted, and the edits a task you were given needs, without asking first.
- Never add `Co-Authored-By` trailers or any AI attribution to commits or PRs.
- No comments in code, in any language, docstrings included (JSDoc, `///`). A docstring stays only on what three or more other files use, to say what the name and signature cannot. Comments in config files are fine.
