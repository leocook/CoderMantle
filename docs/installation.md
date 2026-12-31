# Installation and removal

## Choose where to install

Use a regular macOS account with an APFS home directory. Install Codex CLI, Claude Code and Pi under that account, using their default configuration directories. All three clients are required for the v0.1.0 preset. Initialize them once, then close them.

Use a separate macOS account if another manager already owns these skills, a project uses sensitive data, or you have a working `agent-skills` setup. Both tools write to the same client discovery directories. Renaming the CLI alone does not isolate them.

## Install the CLI

Have Python 3.11+, Git and either uv or pipx available. The initial component fetch uses GitHub. Optional memory also needs Node.js, npm, native SQLite build support and access to the embedding model. Read [memory and privacy](memory.md) before enabling it.

From the root of a trusted CoderMantle checkout or unpacked source archive, choose one installation method.

```sh
uv tool install .
```

Or use pipx.

```sh
pipx install .
```

Check that the executable is on your shell’s PATH.

```sh
command -v codermantle
codermantle --help
codermantle init --dry-run
```

Installing the CLI and applying the client configuration are separate operations. The preview is also the default for `codermantle init`. Resolve any reported conflicts before continuing. Keep your own backup of client settings, especially before changing native plugin registrations.

## Apply the recommended preset

Choose the installation mode **before** applying. For optional memory, follow the [memory path](memory.md#install-with-memory) instead of applying the skills-only command.

For skills and workflow rules only, keep the clients closed and run the following.

```sh
codermantle init --apply
codermantle status
codermantle doctor
codermantle manual
```

The initial installation pins Matt Pocock Skills 1.3.2 and Superpowers 7.1.0. It also stages Superpowers 6.3.0 as a fallback. Restart the clients and [verify the behavior](workflows.md#check-the-behavior).

### Using a trusted local version cache

`codermantle init --offline DIR` accepts a compatible directory of versioned checkouts. Each component directory must contain the matching tag and commit checkout, including Git metadata. A skills-only installation needs both Superpowers versions and Matt Pocock Skills. For example, on a mounted private volume with a prepared cache, preview the operation first.

```sh
cache="/Volumes/Private/versions"
codermantle init --offline "$cache"
codermantle init --offline "$cache" --apply
```

The default cache location on a CoderMantle source machine is `~/.local/share/codermantle/versions/`. Copy that directory with Git metadata intact to the volume. The example assumes each checkout lives below the component name, such as `superpowers/v7.1.0-522986dabe61/`.

Use only a verified cache from a trusted machine. For memory, the source copy must include compatible runtime dependencies for the same CPU and Node ABI. Register the native plugins separately. Native registrations or model downloads may still need network access. A cache contains executable code and may include local Git metadata. Keep it out of public releases.

## Check for updates

```sh
codermantle check
codermantle check superpowers
```

For a weekly reminder, schedule `codermantle check` in a scheduler of your choice. Use the absolute executable path from `command -v codermantle`. Configure one weekly run, collect the report privately and review upstream changes. The CLI does not create a recurring job. Keep `update` out of the scheduled command.

## Update or roll back components

Close active clients before changing versions. If you use memory, wait for synchronization to finish and take a [private export](migration.md) before changing the runtime.

```sh
codermantle status
codermantle update all
codermantle doctor
```

The default candidate is the highest eligible stable release published at least seven days ago. This delay gives you time to review changes. Confirm the release in an interactive terminal. To update one component, replace `all` with `superpowers`, `matt` or `memory` if enabled. A single-component `--version X.Y.Z` explicitly selects a release and bypasses the waiting period.

The CLI package itself has its own version. Component updates do not upgrade the installed Python package.

Review the rollback target before switching.

```sh
codermantle rollback
codermantle rollback --apply
```

At first installation the fallback changes Superpowers to 6.3.0. After updates, consult `status` for the previous versions. Use `codermantle rollback memory` to preview a memory-only rollback, then add `--apply` if a previous managed memory version exists. Conversation data stays in place.

Other programs may edit [shared client files](architecture.md#shared-client-files) between operations. Upgrades and rollbacks leave those files in place. Before uninstalling, keep the original transaction backups intact so the CLI can identify which values it added.

## Remove the integration

1. Close the clients. Wait for any background sync to finish. Keep a copy of customized rules and private history.
2. Preview the removal with `codermantle uninstall`. Inspect any mismatched files before proceeding. The manager stops to protect conflicting edits.
3. Run `codermantle uninstall --apply` to remove managed entries. Your customized shared rules, private conversation data, backups and version cache may remain on disk.
4. If you registered memory plugins, **disable or uninstall the native plugins separately before reopening clients**. Removing managed settings may restore upstream defaults for automatic summaries. Remove the local marketplace registration only after removing its plugin.
5. Once satisfied, remove the CLI with `uv tool uninstall codermantle` or `pipx uninstall codermantle`, matching the installer you used.

Keep the CLI installed if a transaction needs recovery. See [interrupted changes](troubleshooting.md#interrupted-changes).
