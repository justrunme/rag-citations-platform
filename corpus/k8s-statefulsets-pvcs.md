---
id: k8s-statefulsets-pvcs
title: StatefulSets and PersistentVolumeClaims for stable storage
source_url: https://docs.platform.example/storage/k8s-statefulsets-pvcs
updated_at: "2026-04-06"
owner: platform-sre
access: public
acl: ["public"]
---

# StatefulSets and PersistentVolumeClaims for stable storage

A StatefulSet gives each replica a stable network identity and stable storage. Use it for databases, queues, and other processes that cannot be treated as interchangeable cattle.

## volumeClaimTemplates and PVC identity

`volumeClaimTemplates` creates one PersistentVolumeClaim per replica. Pod `db-0` mounts `data-db-0`. After a restart, `db-0` reattaches the same PVC. Deleting the StatefulSet does not delete those PVCs unless `persistentVolumeClaimRetentionPolicy` is set to delete them.

StorageClass `volumeBindingMode: WaitForFirstConsumer` delays volume provisioning until the Pod is scheduled, which keeps the volume in the same zone as the node. `ReadWriteOnce` volumes cannot attach to two nodes at once. A stuck attach after a node failure blocks the replacement Pod until the old attachment is released.

## Ordered rollout and headless Service

The default `podManagementPolicy` is `OrderedReady`. `db-1` starts only after `db-0` is Ready. Parallel management is available when the application can form a cluster without ordinal order.

A headless Service provides DNS names such as `db-0.db.namespace.svc.cluster.local`. Clients that need a primary should use the application protocol, not the ordinal, unless the operator documents that `db-0` is always primary.

Back up PVCs with volume snapshots or an application-aware tool. Restoring a snapshot into a new PVC and pointing a new StatefulSet at that data is safer than mutating the live claim in place.
