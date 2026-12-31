# CoderMantle

**Different agents. Same skills. Shared memory.**

[简体中文](README.zh-CN.md) · [Installation](docs/installation.md) · [Workflows](docs/workflows.md) · [Memory and privacy](docs/memory.md) · [Architecture](docs/architecture.md)

Use one set of coding skills and workflow rules in Codex CLI, Claude Code and Pi on the same Mac. Start a bug investigation in one client, then switch to another without setting up the skills again. Optionally let each client search local history for the original decision.

**v0.1.0** targets macOS on APFS, with all three clients installed under one user account at their default paths. This is a source release. Shared conversation memory is off by default.

## What changes in daily use

| You ask for | The recommended workflow |
| --- | --- |
| A translation or a quick explanation | Answer directly. |
| Help clarifying an idea | Use Matt Pocock’s `grilling` when an interview is useful. Keep earlier decisions. |
| A fix for a reproducible bug | Use `diagnosing-bugs` to reproduce it, identify the cause and retest the fix. |
| A plan for an approved design | Read the upstream Superpowers `writing-plans` skill on demand. |
| A decision from a past conversation | With memory enabled, the agent can search and read the local archive. |

These are model instructions. Project rules, tool access and the selected model affect what actually happens. [Inspect the calls that verify a workflow](docs/workflows.md#check-the-behavior).

## Quick start

Install [Python 3.11+](https://www.python.org/), Git, all three clients and either [uv](https://docs.astral.sh/uv/) or [pipx](https://pipx.pypa.io/). Clone the repository, install the CLI and preview changes. If you already have the source directory, start there and skip the first two commands.

```sh
git clone https://github.com/leocook/CoderMantle.git
cd CoderMantle
uv tool install .
codermantle init --dry-run
```

For pipx, use `pipx install .` in place of `uv tool install .`. Running `codermantle init` without flags also previews changes.

> **Before applying**
>
> If you already use `agent-skills`, keep it in place. Both tools need the same client entry points. Try CoderMantle under a separate macOS account.
>
> If you want shared history, follow the [memory setup](docs/memory.md) before applying. The steps below install skills only.

Close the clients, review the preview, then apply and inspect the installation.

```sh
codermantle init --apply
codermantle status
codermantle doctor
codermantle manual
```

Restart the clients. Try one of these prompts **inside** a client.

| Client | Input |
| --- | --- |
| Codex CLI | `$writing-plans The retry design is approved. Outline the steps only.` |
| Claude Code | `/writing-plans The retry design is approved. Outline the steps only.` |
| Pi | `/skill:writing-plans The retry design is approved. Outline the steps only.` |

## What you install

| Component | Initial version | How it is used |
| --- | --- | --- |
| [Matt Pocock Skills](https://github.com/mattpocock/skills) | 1.3.2 | 27 skills. Upstream metadata controls which may run automatically. |
| [Superpowers](https://github.com/obra/superpowers) | 7.1.0 | 15 named skills and a general entry point. The original skills stay outside automatic discovery. |
| [Episodic Memory](https://github.com/obra/episodic-memory) | [1.6.0, pinned commit](https://github.com/obra/episodic-memory/commit/7e06519357777badd7a115d2014a7ef845904310) | Optional local archive, text and vector search, and access to original conversations. Automatic summaries stay disabled. |

## Maintain the installation

| Command | Purpose |
| --- | --- |
| `codermantle check` | Check upstream releases. The default candidate must be at least seven days old. |
| `codermantle update all` | Review proposed component versions and confirm in a terminal. |
| `codermantle rollback` | Preview a return to the previous set of managed versions. |
| `codermantle uninstall` | Preview removal of managed entries. Conversation history stays on disk. |

Updates and rollbacks preserve external Claude Code hooks, unrelated settings and text outside the managed instruction blocks. Uninstall removes only the additions made during setup. [Review a conflict](docs/troubleshooting.md#shared-client-files) if another tool edits a required entry or writes during a transaction.

See [updates and safe removal](docs/installation.md), [moving private history to another Mac](docs/migration.md) and [troubleshooting](docs/troubleshooting.md). Installation and release checks require network access. Model calls may send retrieved context to the provider you selected.

## Project

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Verification](docs/verification.md) · [Changelog](CHANGELOG.md) · [MIT license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
