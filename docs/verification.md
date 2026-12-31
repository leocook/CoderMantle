# Verification for 0.1.0

The release targets one macOS account on APFS with Codex CLI, Claude Code and Pi. Test the integration in a disposable account before using personal data. Use fabricated messages. A clean test home needs distinct client configuration, caches and session directories, not only a new project directory.

## Reproducible local checks

From the repository root with Python 3.11 or later and Node.js available, run the following.

```sh
PYTHONPATH=src python3 -B -m unittest discover -s tests -v
node --check src/codermantle/memory/probe.mjs
node --check src/codermantle/integrations/pi/worker.mjs
```

The suite uses temporary homes and fixtures. It includes failure injection during switching and recovery, legacy configuration conflicts, manual skill policies, stable release selection, memory-only rollback and cross-directory archive migration. Network downloads, production credentials and model access are unnecessary for the suite.

## Release rehearsal

| Scenario | What was exercised locally |
| --- | --- |
| Default setup | Install a wheel into a temporary tool environment. Preview, install, repeat and inspect both 43-entry discovery roots. Restore custom instructions on uninstall. |
| Release switching | Switch Superpowers from 7.1.0 to 6.3.0. The number of manual commands goes from 16 to 15. Decline an update, then confirm it and verify that all 16 return. |
| Optional memory | Register the two native plugins in test homes. Exercise both a network install and a trusted local version cache. Verify SQLite, the embedding model, registration and a separate Pi worker. |
| Shared configuration | Simulate an IDE replacing Claude hooks, changing JSON formatting, adding permissions, editing both instruction files and extending the Codex environment. Compare all four files byte for byte across rollback, declined update and confirmed update. Check that uninstall keeps later edits and pre-existing grants. |
| Conflicts | Remove a required permission, change each summary flag, alter a marker and disable the plugin. Verify that each blocks the switch. Inject concurrent writers in transaction and recovery tests. |
| Hook trust | An unapproved Codex SessionStart hook is reported by the client and causes the memory health check to stop. No approval is copied into a new account. |
| Shared data | Create one synthetic transcript per client. Sync explicitly. Use each native MCP server and the Pi worker to search and read the other two sources. Check original text, archive paths and absence of new summaries. |
| Removal and reinstall | Export and import synthetic history in a second home. Remove and reapply the integration with an existing index. Verify that the three messages are still readable and the archive survives uninstall. |

The checks exercise software and tool calls. They do not establish that a particular model will choose a workflow, search unprompted or run a background hook without user approval. For those checks see [workflow examples](workflows.md#check-the-behavior) and [memory testing](memory.md). Native plugins are registered separately and should be removed separately when retiring a deployment.

## Package inspection

Follow the [distribution checklist](../CONTRIBUTING.md#review-the-distribution). Keep the repository independent of local version trees, private snapshots and logs. Only the public npm dependency lock ships with the memory adapter. A real user archive never belongs in a release fixture.
