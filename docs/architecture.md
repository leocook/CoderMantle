# How CoderMantle connects three clients

A single macOS user owns the installation. The CLI manages versions and client entry points. Each client interprets the workflow instructions and decides when to call tools. CoderMantle requires no central service.

```mermaid
flowchart TB
    CLI["CoderMantle CLI"] --> Registry["Pinned local versions"]
    CLI --> Policy["Shared workflow rules"]
    CLI --> Shared["Client settings and marked instructions"]
    External["User and third-party edits"] -->|other entries| Shared
    Shared --> Codex
    Shared --> Claude
    CLI --> Journal["Backups and recovery state"]
    Registry --> Matt["Matt Pocock Skills"]
    Registry --> SP["Superpowers source"]
    Registry -->|opt in| EM["Episodic Memory runtime"]
    Matt --> Entries["Two skill directories"]
    SP -->|explicit shortcuts| Entries
    Policy -->|on demand| SP
    Policy --> Clients
    Entries --> Clients
    subgraph Clients["Three clients"]
        Codex["Codex CLI"]
        Claude["Claude Code"]
        Pi["Pi"]
    end
    EM -->|physical copy| Codex
    EM -->|runtime links| Claude
    EM -->|extension and worker| Pi
    Clients <-->|optional local search and sync| DB[("Private archive and SQLite index")]
```

## Where files live

| Path relative to the home directory | Role |
| --- | --- |
| `.config/codermantle/AGENTS.md` | Shared workflow instructions. This is the place to customize the policy. |
| `.config/codermantle/marketplace/` | Local Claude Code marketplace definition for the optional plugin. |
| `.local/share/codermantle/` | Versioned checkouts, aliases to the active components and generated shortcuts. |
| `.local/state/codermantle/` | Private installation records, backups, version history and recovery state. |
| `.agents/skills/` | Entries discovered by Codex CLI and Pi. |
| `.claude/skills/` | Entries discovered by Claude Code. |
| `.config/superpowers/` | Episodic Memory’s own storage, including the archive and index. May predate CoderMantle. |

The preset adds a marked block to each of `.codex/AGENTS.md` and `.claude/CLAUDE.md`. The first asks Codex to consult the shared file on relevant tasks. The second imports it into Claude Code. Pi’s `.pi/agent/AGENTS.md` points directly to the shared file. A pre-existing Pi instruction file requires a conflict review. These are user-level changes across projects. Project instructions still matter.

The default pins expose 43 entries in each discovery root. The 27 Matt skills link to upstream directories. The 16 Superpowers shortcuts live under `.local/share/codermantle/manual/`. Each declares `disable-model-invocation: true` and sets `allow_implicit_invocation: false` for Codex. Workflow instructions can still direct a client to read an upstream file for a specific task.

## How the skill paths work

The [initial version lock](../src/codermantle/presets/recommended/versions.lock) records the Git repositories, versions and commits. Each checked-out component has a stable alias under `~/.local/share/codermantle/`.

- `mattpocock-skills` supplies individual skill directories. Both discovery roots link to the same upstream content.
- `superpowers` supplies the original instructions and resources. The discovery roots see small explicit shortcuts. Each shortcut refers to the active alias so it follows a version change.
- `episodic-memory` supplies runtime code when enabled. Codex fingerprints a physical plugin tree. Claude Code uses links for its runtime, and Pi invokes a worker through an extension.

The version lock for Episodic Memory points to a compatibility commit later than the `v1.6.0` tag. Replacing that commit with the tag changes the source.

## Shared client files

| Path | Required content | Content controlled by other tools |
| --- | --- | --- |
| `~/.codex/AGENTS.md` and `~/.claude/CLAUDE.md` | One intact CoderMantle instruction block per file | Prose before and after the block |
| `~/.codex/.env` with memory | A single active `EPISODIC_MEMORY_SKIP_SUMMARIES=1` assignment | Comments and unrelated variables |
| `~/.claude/settings.json` with memory | The summary flag in `env` and the two explicit `permissions.allow` entries if installed with `--grant-read` | Other grants, hooks, unrelated plugins and personal settings |

The CLI also checks for conflicting plugin registrations and memory location overrides. It checks the installed memory plugin and its own hooks independently of other Claude Code hooks. During a component switch the four shared files stay in place. Their full fingerprints detect concurrent changes during the operation. Generated shortcuts, links and runtime files retain their integrity checks between commands.

The original installation record and verified backup distinguish existing entries from additions. The same records work with earlier 0.1.0 installations. Removing the integration restores exact original bytes when a file still matches its installation fingerprint. For an edited file the CLI subtracts its own changes from the current content. JSON may be reformatted during this merge. A file already meeting the requirements at installation is left alone.

## How changes are applied

The CLI stages files under the private state directory, records the expected content and acquires a single-writer lock for changes. It checks that targets still match the plan, saves originals and verifies the applied configuration. A pending journal helps restore files after interruption. Treat transactions as sensitive because they may include personal configuration. A different writer changing managed files can require manual review.

## What a rollback covers

Switching managed versions affects the selected components, generated entries and active references. Restart clients to pick up changes. On memory updates, review Codex hook trust again if prompted.

Treat the archive, conversation index and existing summaries as user data. A component rollback leaves these intact. A separate [private export](migration.md) is how to recover conversation history. Restoring client settings or removing the integration is a different operation covered in [installation and removal](installation.md).
