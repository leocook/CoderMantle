# Choosing a workflow

The [recommended policy](../src/codermantle/presets/recommended/AGENTS.md) asks clients to use one workflow per phase. To customize a deployment, edit `~/.config/codermantle/AGENTS.md` after installation. Keep a private copy of your changes. Preserve the upstream skill files and generated shortcuts so that version checks can detect drift.

## Everyday requests

| Situation | Expected action |
| --- | --- |
| Chat, translation, tool comparison or an explanation | Answer directly, even when the prompt mentions “Superpowers”. |
| A small, well-defined change | Make the scoped change and verify it. |
| A requirement that needs clarification | Use Matt Pocock’s `grilling` when an interview helps. `grill-me` is its manual entry. |
| An ordinary bug | Use `diagnosing-bugs`, reproduce the failure and isolate the cause before editing. |
| A difficult concurrency bug or a failed previous fix | Use `systematic-debugging` directly. |
| A design decision still open after an interview | Address the remaining choices. Carry forward the decisions already made. |
| Design approved, plan requested | Use `writing-plans` and stop at the plan. |
| Plan approved, implementation requested | Use `executing-plans` with upstream test-driven development. |

An explicit skill request overrides the usual selection for that task. When switching clients, include the location of the approved design, decisions already made and the scope of the current request. That also works when memory is disabled.

## Manual Superpowers commands

Use `codermantle manual` in a terminal for the current list. Type the entries below **in the client prompt**. Each explicit shortcut reads its matching upstream instructions. The general shortcut begins with `using-superpowers` and selects a phase.

| Goal | Codex CLI | Claude Code | Pi |
| --- | --- | --- | --- |
| Select a phase | `$superpowers` | `/superpowers` | `/skill:superpowers` |
| Read the entry instructions | `$using-superpowers` | `/using-superpowers` | `/skill:using-superpowers` |
| Explore design decisions | `$brainstorming` | `/brainstorming` | `/skill:brainstorming` |
| Write a plan | `$writing-plans` | `/writing-plans` | `/skill:writing-plans` |
| Implement a plan | `$executing-plans` | `/executing-plans` | `/skill:executing-plans` |
| Investigate a failure | `$systematic-debugging` | `/systematic-debugging` | `/skill:systematic-debugging` |
| Work test-first | `$test-driven-development` | `/test-driven-development` | `/skill:test-driven-development` |
| Verify a result | `$verification-before-completion` | `/verification-before-completion` | `/skill:verification-before-completion` |
| Request review | `$requesting-code-review` | `/requesting-code-review` | `/skill:requesting-code-review` |
| Evaluate review feedback | `$receiving-code-review` | `/receiving-code-review` | `/skill:receiving-code-review` |
| Use Git worktrees | `$using-git-worktrees` | `/using-git-worktrees` | `/skill:using-git-worktrees` |
| Finish a branch | `$finishing-a-development-branch` | `/finishing-a-development-branch` | `/skill:finishing-a-development-branch` |
| Delegate a plan | `$subagent-driven-development` | `/subagent-driven-development` | `/skill:subagent-driven-development` |
| Dispatch parallel work | `$dispatching-parallel-agents` | `/dispatching-parallel-agents` | `/skill:dispatching-parallel-agents` |
| Inspect a Superpowers session | `$diagnosing-superpowers` | `/diagnosing-superpowers` | `/skill:diagnosing-superpowers` |
| Author a skill | `$writing-skills` | `/writing-skills` | `/skill:writing-skills` |

If passing a Codex prompt through a shell, use single quotes around the prompt so the shell keeps the dollar sign.

```sh
codex exec '$writing-plans The retry design is approved. Return the plan in chat only.'
```

## Check the behavior

Start a fresh session in a disposable project for each case. Inspect tool calls and file reads, including delegated work. Menu visibility alone tells you only that a shortcut is discoverable.

1. Ask for a translation of “Superpowers”. No development skill should load.
2. Invoke the planning shortcut with an approved design and request a plan only. Expect a read of the upstream `writing-plans/SKILL.md` and no implementation.
3. In a sample project, report that pagination returns three pages for 20 items at size 10. Check for a failing case and controls at 19 and 21 before a fix. Ask for the cause and the result of rerunning the same cases.
4. For a new feature under the upstream TDD workflow, inspect the first failing test, the minimal change that makes it pass and the final regression run.

Models vary in how they follow instructions. `codermantle doctor` can check the installation. It cannot establish that a model investigated the cause or chose a specific workflow.
