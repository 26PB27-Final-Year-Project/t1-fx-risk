# Safe local workspace maintenance

Stop the API and worker before backup or archiving. Finish or cancel pending jobs;
maintenance refuses queued/active jobs and recent worker heartbeats. Do not run
standalone generation commands during maintenance.

```sh
uv run --no-sync python -m t1fx.cli workspace inventory
uv run --no-sync python -m t1fx.cli workspace backup --output ../t1fx-backup.zip
uv run --no-sync python -m t1fx.cli workspace restore --archive ../t1fx-backup.zip --destination ../restored-artifacts
uv run --no-sync python -m t1fx.cli --artifacts ../restored-artifacts start
```

Backup includes all files and a consistent SQLite snapshot, with SHA-256 checksums.
It rejects symlinks and existing destination files. Restore checks every entry,
rejects path traversal/duplicates and archives above 10 GiB, and publishes only
after verification into a **new** directory. Treat backups as sensitive if you
later import private data; checksums detect damage, not malicious substitution.

To inspect an artifact before archiving:

```sh
uv run --no-sync python -m t1fx.cli workspace archive --kind dataset --id dataset-REPLACE_WITH_ID
```

Use a real ID from the application. The default is a dry run. Add `--apply` to
move an unreferenced artifact to `.archive/`. No purge is performed. References
from models, experiments, studies, research reports and even historical jobs block
the operation. A malformed JSON file stops the scan rather than guessing that
deletion is safe. Archive dependent records first where possible; a full workspace
backup and a new workspace are often simpler for resetting a research session.

If a maintenance process crashes, verify no maintenance process remains before
manually removing `.maintenance.lock`. Never remove a live process's lock.
