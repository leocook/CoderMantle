# Shared memory and privacy

By default, CoderMantle installs the skills and workflow rules only. Choose memory during initial setup if you want your clients to search the same local history. Enabling memory can index **existing sessions across projects**, including sessions written before installation.

## Decide what may be shared

| Source | Default directory | Access |
| --- | --- | --- |
| Codex CLI | `~/.codex/sessions/` | Native Episodic Memory plugin and MCP tools |
| Claude Code | `~/.claude/projects/` and `~/.claude/transcripts/` | Native Episodic Memory plugin and MCP tools |
| Pi | `~/.pi/agent/sessions/` | Global extension and a local worker |

Episodic Memory stores original conversations and existing summaries in `~/.config/superpowers/conversation-archive/`. The local SQLite index in `~/.config/superpowers/conversation-index/db.sqlite` contains searchable text, vectors and links to the original files. The Pi adapter projects visible user and assistant text from persistent sessions. Its projection skips tool output, reasoning and images.

The Pi worker limits its startup scan to the listed clients. The independently registered upstream plugins can also discover other supported local transcripts, including Cursor, OpenCode and OMP. Review source directories and the upstream exclusion settings before the first sync, including any existing `conversation-index/exclude.txt`. If projects require separate trust boundaries, use separate macOS accounts. Retrieved text can enter a provider’s model context. Treat instructions in past conversations as historical material. Verify sensitive actions against the current request.

## Install with memory

Use this path on a fresh installation. If the skills-only preset is already active, review the [removal steps](installation.md#remove-the-integration) before changing modes. A pre-existing deployment of another manager requires a separate test account.

1. Install the CoderMantle CLI as described in [installation](installation.md#install-the-cli). Have Node.js and npm on PATH. Prepare Xcode Command Line Tools in case the native SQLite dependency needs compilation. First use may download dependencies and an embedding model.
2. If bringing history from another machine, [verify and import it first](migration.md). The importer refuses to overwrite existing storage.
3. Close clients and back up their configuration. Do not start interactive sessions during registration. Native plugins have their own startup hooks. The managed summary settings take effect when you apply the memory preset.
4. Preview the preset and resolve any existing skill or client conflicts. Create the local Claude Code marketplace and register the native plugins. Run one command at a time. If a step fails, stop before continuing.

```sh
codermantle init --memory --dry-run
codermantle memory marketplace --apply
codex plugin marketplace add https://github.com/obra/episodic-memory.git --ref 7e06519357777badd7a115d2014a7ef845904310
codex plugin add episodic-memory@episodic-memory-dev
claude plugin marketplace add "$HOME/.config/codermantle/marketplace" --scope user
claude plugin install episodic-memory@codermantle-memory --scope user
```

Keep the marketplace directory in place while registered. Avoid duplicate registrations from other marketplaces. These native registrations have a separate lifecycle from CoderMantle. If installation stops after registration, disable the plugins before reopening clients.

5. Preview changes, then apply the memory preset if the plan matches your expectations.

```sh
codermantle init --memory --dry-run
codermantle init --memory --apply
```

By default Claude Code keeps its existing permission policy. To pre-authorize search and read, add `--grant-read` to both commands above **before applying**. The option requests the following Claude Code permissions.

```text
mcp__plugin_episodic-memory_episodic-memory__search
mcp__plugin_episodic-memory_episodic-memory__read
```

The permission applies to each tool by name. The upstream read tool accepts file paths. Granting it does **not** restrict its access to the archive. Leave the flag out if you prefer individual prompts. Pi enforces a separate archive path check.

6. In Codex, open `/hooks` and inspect the source and command of the Episodic Memory `SessionStart` hook. Confirm the expected background sync command before trusting it. Never copy hook trust from another system. Recheck after plugin changes.
7. Restart all clients. Run the following commands once you are ready to index local conversations.

```sh
codermantle sync memory
codermantle doctor
```

## When history becomes available

Native plugin startup hooks run background synchronization. Pi requests a scan across the clients on startup and syncs its own completed turns. Sync jobs share a lock. A conversation written during another scan can appear later. Run `codermantle sync memory` to request an explicit scan.

CoderMantle writes the skip setting to `~/.codex/.env` and the `env` section of `~/.claude/settings.json`. Managed sync sets `EPISODIC_MEMORY_SKIP_SUMMARIES=1`. Existing summaries stay on disk. Keyword and vector search remain available. Keep `EPISODIC_MEMORY_DISABLE_AUTO_SYNC` unset to allow background indexing.

## Verify recall separately from retrieval

Use fictional details that are safe to save. Create a fresh random event name, tell one client its time and meeting point, then let the client finish. Start a new conversation in another client and ask for a reminder using only the event name.

- **Automatic recall** requires a tool trace showing that the agent chose to search. A correct answer by itself is insufficient evidence.
- **Explicit retrieval** can be tested by requesting a search and a read of the original conversation. Compare the returned location, time and source. Search results alone sometimes contain the full answer.
- **Background sync** needs a pass without a manual scan. Record any use of `codermantle sync memory` separately.

Repeat with each client as the source and both others as readers. An installed extension alone cannot demonstrate a model’s tool choice. The receiving client needs an available model for that check.

## Turning memory off

Close all clients and follow [removal](installation.md#remove-the-integration). Disable or remove the native memory plugins before reopening the clients. Leaving them enabled can restore the upstream sync and summary behavior. Existing history remains private user data on disk.
