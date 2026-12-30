---
id: k8s-resource-quotas
title: ResourceQuotas and LimitRanges for namespace capacity
source_url: https://docs.platform.example/cluster/k8s-resource-quotas
updated_at: "2026-04-08"
owner: platform-sre
access: public
acl: ["public"]
---

# ResourceQuotas and LimitRanges for namespace capacity

ResourceQuota caps the total consumption of a namespace. LimitRange sets default, minimum, and maximum values for individual Pods and containers. Together they stop one tenant from exhausting cluster CPU, memory, or object counts.

## ResourceQuota hard limits

A quota can limit `requests.cpu`, `requests.memory`, `limits.cpu`, `limits.memory`, PersistentVolumeClaim storage, and object counts such as `count/pods` or `count/services`. After a quota is in place, Pods that omit requests are rejected if the quota tracks those resources.

```yaml
apiVersion: v1
kind: ResourceQuota
metadata:
  name: tenant-quota
spec:
  hard:
    requests.cpu: "20"
    requests.memory: 40Gi
    persistentvolumeclaims: "20"
    count/pods: "80"
```

Quota is namespaced. Cluster-scoped objects are outside ResourceQuota. GPU quotas should include the extended resource name used by the device plugin, such as `requests.nvidia.com/gpu`.

## LimitRange defaults

A LimitRange can inject default CPU and memory requests and limits when a container omits them. It can also reject containers that request more than a maximum. Default limits that are far above requests hide noisy-neighbor risk. Set defaults that match the tenant SLO class.

When a create call fails with a quota error, inspect `kubectl describe resourcequota` in the namespace. Raising quota is a capacity decision. Do not disable LimitRange to make a broken manifest admit.
