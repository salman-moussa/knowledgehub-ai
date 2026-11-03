# Restore records

A backup counts only after it has been restored. `deploy/restore_test.sh` restores a dump into the scratch
database `kh_restore_test`, compares row counts with the live database, runs one pgvector query and drops the
scratch database again. It never changes the live database `knowledgehub`.

Paste the output of every restore test below, under a heading with the date and time (UTC), the dump file name
and the scratch database name. Paste the script output only, never anything from `deploy/.env`.

<!-- TODO(lab-11): Task 10. Add "## Restore test <UTC date and time>" with the dump name and the output. -->
