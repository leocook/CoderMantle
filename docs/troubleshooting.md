# Troubleshooting

Start with `codermantle status` and `codermantle doctor` for an existing deployment. For a fresh account, run `codermantle init --dry-run`. Keep raw diagnostics private.

## Installation conflicts

| Symptom | First check |
| --- | --- |
| Existing `agent-skills` or conflicting entries | Preserve the existing deployment. Test under another macOS account. Both managers need the same discovery roots. |
| A client, Git or Node is missing | Check the PATH in the terminal running CoderMantle. Verify all three client executables. Memory also needs Node and npm. |
| A target is redirected | Inspect parent directory links and custom client home variables. v0.1.0 supports physical, default paths under the current home. |
| A local skill or command has the same name | Identify its owner before deciding which version to keep. Do not overwrite it to bypass preflight. |
| A managed file changed after installation | Back up both versions and review the difference. Reconcile the edits before retrying. Keep personal workflow rules in the shared policy file. |

## Shared client files

An editor or IDE can update its own Claude Code hooks between commands. A change to those hooks alone should pass the shared-file checks. Avoid restoring a complete settings file over newer edits.

- For a missing permission, review the [two optional tools](memory.md#install-with-memory) and your decision to pre-authorize them. Updates never silently reinstate withdrawn permissions.
- Check both summary flags, conflicting storage overrides and duplicate JSON keys. Keep one active `EPISODIC_MEMORY_SKIP_SUMMARIES=1` line in the Codex environment file.
- Keep one pair of `<!-- codermantle:start -->` and `<!-- codermantle:end -->` markers in each client instruction file. Compare the block with the installation backup or preset. Keep personal instructions outside it.
- For concurrent changes, wait for the other writer to finish. If a journal remains, follow the recovery procedure below. A recovery conflict preserves the external file and the private transaction for review.

The Codex hook check disables Git transports in its diagnostic subprocess to avoid a marketplace fetch replacing local plugin files. The installed Codex client still decides whether the hook is trusted. Inspect `/hooks` yourself if the result is untrusted. Running the client separately may refresh its cache. If a runtime path fails validation, inspect the plugin installation and the version before retrying.

## Interrupted changes

Close all clients. Wait for active jobs to finish. A lock indicates an operation may still be running. Leave the state directory and backups intact.

If a transaction was interrupted, inspect `codermantle recover` and review the paths. Only then run `codermantle recover --apply`. If recovery reports an unexpected change, preserve the affected file and the transaction directory. Resolve that conflict before retrying. After recovery, run `codermantle status` and either `doctor` for an existing deployment or the install preview for a fresh account.

Use `rollback` for a **completed** version switch that you want to reverse. History recovery uses a separate [private export](migration.md).

## Skills and updates

- **Ordinary chat loads the full workflow.** Check for duplicate marketplace plugins, startup hooks or project instructions that force the entire upstream workflow. Keep the original Superpowers tree outside skill discovery roots.
- **Manual commands are missing.** Restart the client and compare with `codermantle manual`. If a generated entry link is missing, `codermantle sync` can recreate it. This command writes links. Stop if a different file owns the path.
- **A command seems to do nothing.** Check that it was entered in the right client. When invoking Codex through a shell, quote prompts containing `$`. Inspect the read of the matching upstream skill.
- **No upgrade appears.** Check network access and GitHub API limits. The highest published tag can be newer than the seven-day candidate. Preserve the current working version if compatibility checks fail.

## Optional memory

| Symptom | First check |
| --- | --- |
| Codex reports an untrusted or modified hook | Inspect the Episodic Memory `SessionStart` command in `/hooks`. Reconfirm only after reviewing it. Do not transplant a trust record. |
| The hook is absent | Check the pinned registration and Codex plugin directory. A symlink inside the plugin tree may prevent fingerprinting. |
| Claude Code prompts to search or read | This is expected without pre-authorization. Check the tool identity and requested path. Review [permission scope](memory.md#install-with-memory). |
| Old history is searchable, a new turn is missing | Wait for an active scan to finish. Verify that the session was saved in a supported directory and was eligible for indexing. Run `codermantle sync memory` if an immediate scan is needed. |
| Search finds a record but reading fails | Check tool permissions and confirm the returned path is inside the local archive. For a move to a different username, use the [importer](migration.md). |
| Native SQLite or vector checks fail | Check Node compatibility, CPU architecture, the native build toolchain and the model download. Avoid copying mismatched native dependencies. |
| An agent does not spontaneously recall something | Confirm it has a model and access to the tools. Try an explicit search and read. Inspect the trace to distinguish retrieval from model choice. |

## Reinstalling after customizing shared rules

If uninstall preserved a customized `~/.config/codermantle/AGENTS.md`, save it privately and move it aside before reinstalling. Review the new preset and reapply the customizations you still want. Existing instructions that reference the legacy `.config/agent-workflow/AGENTS.md` need manual review before installing.
