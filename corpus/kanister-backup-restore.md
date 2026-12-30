---
id: kanister-backup-restore
title: Kanister backup restore drills and RPO RTO verification
source_url: https://docs.platform.example/data/kanister-backup-restore
updated_at: "2026-03-01"
owner: data-platform
access: public
acl: ["public"]
---

# Kanister backup restore drills and RPO RTO verification

A backup that has never been restored is an untested claim. Kanister runs application-aware backup and restore through Blueprints. Restore drills prove that recovery point objective (RPO) and recovery time objective (RTO) are real.

## Blueprint actions

A Kanister Blueprint defines actions such as `backup`, `restore`, and `delete`. Each action lists phases. Phases run functions in a tools container, for example `KubeTask` to execute a database dump, or `BackupData` to copy artifacts to object storage.

Application-specific Blueprints know how to quiesce a database, copy data, and resume writes. Volume snapshots alone miss in-memory state and application consistency. Prefer a Blueprint that produces a consistent dump for databases, and use volume snapshots for opaque file stores.

ActionSets bind a Blueprint action to a target namespace and object. Profiles point at the object store bucket, prefix, and credentials. Separate profiles for production and drill accounts so a restore test cannot overwrite production backup objects.

## Restore drills

Schedule restore drills into an isolated namespace. The drill restores the latest backup, or a backup of known age, then runs verification queries: row counts, checksum tables, application login, and a read of a canary record written before the backup.

A drill fails if restore completes but the application cannot serve the canary record. Record drill date, backup identifier, restore duration, and verification result. Delete the drill namespace after evidence is stored so leftover volumes do not consume quota.

## RPO and RTO verification

RPO is the maximum acceptable data loss measured in time. If backups run every 15 minutes, the design RPO is 15 minutes plus dump duration, unless continuous archiving is in place. During a drill, compare the canary record timestamp with the restore contents. If the restored data is older than the RPO, the backup schedule or the dump window is wrong.

RTO is the maximum acceptable time to restore service. Measure wall clock from restore ActionSet start until the verification query succeeds. Include namespace prep, volume provision, dump load, and application Ready time. A restore that loads data in ten minutes but leaves the Service without endpoints for another twenty minutes has a thirty minute RTO.

Publish measured RPO and RTO next to the design targets. If measured RTO exceeds the target, change the restore path: warmer standby, parallel volume restore, or a smaller dump format. Re-run the drill after the change.

## Operational constraints

Protect backup buckets with versioning and separate credentials from the application ServiceAccount. Test expiry jobs so they cannot delete the last verified restore point. Keep Blueprint versions in Git. A Blueprint change requires a new drill before production relies on it.
