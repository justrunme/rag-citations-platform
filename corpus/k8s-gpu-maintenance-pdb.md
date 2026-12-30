---
id: k8s-gpu-maintenance-pdb
title: Kubernetes GPU node maintenance with PodDisruptionBudget
source_url: https://docs.platform.example/cluster/k8s-gpu-maintenance-pdb
updated_at: "2026-02-11"
owner: platform-sre
access: public
acl: ["public"]
---

# Kubernetes GPU node maintenance with PodDisruptionBudget

GPU nodes need a controlled maintenance path. Firmware updates, driver rolls, and kernel patches all require the node to leave the schedulable pool without dropping more serving capacity than the workload budget allows.

## PodDisruptionBudget before drain

A PodDisruptionBudget (PDB) limits voluntary disruption. For GPU inference or training pods, set `minAvailable` or `maxUnavailable` on the serving Deployment or StatefulSet. The eviction API used by `kubectl drain` honors the PDB. If evicting a GPU pod would violate the budget, drain blocks until another replica is ready or an operator changes the budget.

A PDB does not protect against involuntary disruption such as a node crash. It only gates voluntary operations: drain, eviction, and cluster autoscaler scale-down that uses the eviction API.

Example intent: keep at least two GPU replicas available during a rolling node drain.

```yaml
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: gpu-infer-pdb
spec:
  minAvailable: 2
  selector:
    matchLabels:
      app: gpu-infer
```

## Cordon then drain

Cordon the node first so the scheduler stops placing new pods:

```bash
kubectl cordon gpu-node-07
```

Then drain. GPU nodes almost always run DaemonSets for device plugins, DCGM exporters, and CNI agents. Drain refuses to proceed while DaemonSet pods remain unless the operator passes the DaemonSet flag. Local scratch on GPU nodes often lives on `emptyDir`, which drain also refuses to delete unless the emptyDir flag is set.

Required drain flags for a typical GPU node:

```bash
kubectl drain gpu-node-07 \
  --ignore-daemonsets \
  --delete-emptydir-data \
  --grace-period=120 \
  --timeout=15m
```

`--ignore-daemonsets` leaves DaemonSet pods in place. Those pods are expected to restart when the node returns. `--delete-emptydir-data` allows eviction of pods that use `emptyDir` volumes. Without that flag, drain exits with an error on GPU pods that cache models or compilers on local disk.

## What drain does not evict

Static pods and mirror pods are not evicted by drain. Pods without a controller may be deleted if `--force` is set, which is unsafe for GPU jobs that hold local checkpoints. Prefer a Job or training operator that recreates work after eviction.

`kubectl uncordon gpu-node-07` returns the node to scheduling after the maintenance window. Confirm device plugin pods are Ready and that `nvidia.com/gpu` allocatable matches the expected device count before sending traffic back.

## Interaction with PodDisruptionBudget during drain

If several GPU nodes drain at once, PDBs still apply per eviction. Parallel drains can stall because each eviction waits for the same replica budget. Drain one failure domain at a time, or temporarily raise `maxUnavailable` with a recorded change. After maintenance, restore the original PDB so later upgrades keep the intended disruption limit.
