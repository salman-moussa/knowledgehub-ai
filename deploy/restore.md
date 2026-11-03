# Restore records

A backup counts only after it has been restored. `deploy/restore_test.sh` restores a dump into the scratch
database `kh_restore_test`, compares row counts with the live database, runs one pgvector query and drops the
scratch database again. It never changes the live database `knowledgehub`.

Paste the output of every restore test below, under a heading with the date and time (UTC), the dump file name
and the scratch database name. Paste the script output only, never anything from `deploy/.env`.

## How to run the restore test

On the server, from the repository root:

```bash
deploy/backup.sh                     # a fresh dump in ~/backups (BACKUP_DIR), mode 600
deploy/restore_test.sh               # the newest knowledgehub-*.dump; or pass a dump file as the argument
echo $?                              # 0 only when every table says OK and the vector query works
```

Checks of the scripts themselves (acceptance criteria of Prompt 1):

```bash
ls -l ~/backups                                              # every dump -rw-------
dcp stop db; deploy/backup.sh; echo $?; dcp start db         # non-zero, and no new file in ~/backups
head -c 1000 "$(ls -1t ~/backups/knowledgehub-*.dump | head -n 1)" > /tmp/broken.dump
deploy/restore_test.sh /tmp/broken.dump; echo $?             # pg_restore fails, non-zero exit
rm /tmp/broken.dump
shellcheck deploy/backup.sh deploy/restore_test.sh           # no warnings
```

A `DIFF` only on `conversations` or `messages` means someone chatted after the dump: run `deploy/backup.sh`
again and the restore test straight after it. `documents`, `chunks` and `inventory.orders` must always match.

## Restore test 2026-11-03T10:29Z
Dump: knowledgehub-20261103T102856Z.dump   Scratch database: kh_restore_test
Run on the local Compose stack (offline model, synthetic embeddings cache), not on a course server.
```text
users                  live=5        restored=5        OK
knowledge_bases        live=4        restored=4        OK
documents              live=43       restored=43       OK
chunks                 live=305      restored=305      OK
conversations          live=2        restored=2        OK
messages               live=4        restored=4        OK
inventory.orders       live=500      restored=500      OK
vector query on restored chunks: OK
restore test PASSED
```

## Restore test 2026-11-03T11:38Z
Dump: knowledgehub-20261103T113757Z.dump   Scratch database: kh_restore_test
Run on the local Compose stack at version f8bc553 (offline model, synthetic embeddings cache, acceptance uploads
loaded), not on a course server.
```text
users                  live=5        restored=5        OK
knowledge_bases        live=6        restored=6        OK
documents              live=64       restored=64       OK
chunks                 live=502      restored=502      OK
conversations          live=15       restored=15       OK
messages               live=38       restored=38       OK
inventory.orders       live=500      restored=500      OK
vector query on restored chunks: OK
restore test PASSED
```
