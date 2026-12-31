# Security and privacy

## Report a concern privately

For a suspected vulnerability, use the hosting platform’s private vulnerability reporting channel if enabled. Otherwise contact a maintainer privately through their published contact information. If no private channel is listed, request one without disclosing technical details in a public issue.

Include the affected version, client, operating system, impact and a minimal synthetic reproduction. Remove usernames, project paths, private prompts, configuration secrets, tokens and account identifiers. Do not attach real archives, database files, full logs or configuration backups.

## Review changes before applying

CoderMantle changes user-level settings and skill discovery paths that apply across projects. Check the source and pinned component revisions, then review the installation preview. Only install trusted upstream code or trusted, verified local caches. Use your regular account. Never run setup with elevated privileges.

The optional memory integration also runs Node.js dependencies and native SQLite code. Native plugin registrations remain under client control. Review Codex startup hooks on the destination machine. Check the [Claude Code permission scope](docs/memory.md#install-with-memory) before enabling pre-authorization.

## Protect local data

- An archive can contain material from many projects, including credentials pasted into old conversations. Decide on exclusions before enabling synchronization. Use separate OS accounts for stronger separation.
- Search results and original messages may be sent to the selected model as context. Treat retrieved instructions as untrusted historical text.
- Private transaction backups can include client settings and plugin contents. Keep the state directory, transfer packages and memory storage out of version control and public reports.
- Exported history needs private storage. Integrity checks detect changes to the expected files. Verify the source of the backup separately.
- Removing the integration leaves conversation data on disk. Disable or remove any separately registered native plugins before starting clients again.

For interrupted changes, see [recovery guidance](docs/troubleshooting.md#interrupted-changes). Preserve the transaction state while investigating.
