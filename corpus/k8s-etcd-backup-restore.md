---
id: k8s-etcd-backup-restore
title: etcd snapshot backup and restore for Kubernetes control planes
source_url: https://docs.platform.example/cluster/k8s-etcd-backup-restore
updated_at: "2026-04-11"
owner: platform-sre
access: public
acl: ["public"]
---

# etcd snapshot backup and restore for Kubernetes control planes

etcd stores Kubernetes API state. A control-plane restore starts from an etcd snapshot. Application backups do not replace etcd snapshots, and etcd snapshots do not replace PersistentVolume backups.

## Snapshot save and retention

Take snapshots with `etcdctl snapshot save` against a healthy member, using the cluster CA and client certificates. Record the etcd version, the Kubernetes version, and the snapshot revision. Store snapshots off the control-plane nodes. Encrypt them at rest. A snapshot on the same disk as etcd is lost with the node.

Schedule snapshots more often than the recovery point objective. After each snapshot, run `etcdctl snapshot status` and keep the last known good copies. Defragmentation and compaction are maintenance tasks. They are not backups.

## Restore procedure

Restore is a disaster action. Stop kube-apiserver. Restore the snapshot onto each etcd member with a new data directory, matching the member name and peer URL expected by the cluster. Start etcd, then start kube-apiserver. Confirm that Nodes, Deployments, and Secrets reappear at the snapshot revision.

A restore rewinds cluster state. Workloads created after the snapshot disappear from the API. PersistentVolume data may still exist on disk and become orphaned. After restore, reconcile GitOps sources, rotate credentials that may have been issued after the snapshot, and run a documented recovery test in a non-production control plane at least once per quarter.
