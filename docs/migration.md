# Move private history to a new Mac

Recreate the tools from a trusted source release. Move history separately on a private, encrypted volume. You can skip this guide entirely for a new installation with an empty archive.

**Import before registering memory plugins or starting any sync on the destination.** An existing archive or index directory, even an empty one, blocks import. Keep the original Mac and the export until the destination passes verification.

## 1. Export from the old Mac

If you want recently finished conversations included and memory is active, run `codermantle sync memory` and wait for it to finish. Quit the clients and wait for background jobs to stop. Replace the sample volume name with your private mounted volume. The parent directory must exist and the final directory must be new.

```sh
backup="/Volumes/Private/CoderMantle-history"
codermantle memory export "$backup"
codermantle memory verify "$backup"
```

The export contains readable conversation data. Use a volume that supports private file permissions. The exporter takes a SQLite snapshot including committed writes in the write-ahead log. It also copies the archive, existing summary files and the optional exclusion list. Keep the package and its manifest together. Verification checks file integrity. Establish the origin of the package separately.

## 2. Import to a fresh account

Install the CLI package on the new Mac. Leave memory plugins unregistered. With the clients closed, verify the trusted export again and compare the reported counts. Investigate any missing source files or validation messages before importing.

```sh
backup="/Volumes/Private/CoderMantle-history"
codermantle memory verify "$backup"
codermantle memory import "$backup"
```

If the home directory changes, the importer updates archive paths in the destination copy. Historical working directories and message text retain their original values. The importer does not merge two libraries. If both computers already have history, keep separate verified exports and choose an empty destination first.

## 3. Verify on the destination

Follow [memory setup](memory.md#install-with-memory). Find a distinctive fact from the old machine and open its original conversation. Confirm that the result uses the new archive path and that a previously saved summary remains available. Check a new conversation too.

The archive supports search across clients. Restoring native conversation sidebars, credentials, hook trust or scheduled jobs is outside the export. The two Macs are independent after the transfer.
