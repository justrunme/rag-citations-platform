---
id: kueue-gpu-admission
title: Kueue GPU admission with ClusterQueue and LocalQueue
source_url: https://docs.platform.example/batch/kueue-gpu-admission
updated_at: "2026-01-28"
owner: ml-platform
access: public
acl: ["public"]
---

# Kueue GPU admission with ClusterQueue and LocalQueue

Kueue admits batch and training jobs against cluster quota before those jobs create pods that consume GPUs. Admission is a queueing decision, not a substitute for the kube-scheduler.

## ClusterQueue and LocalQueue

A ClusterQueue holds cluster-scoped quota. It lists resource groups, covered resources such as `nvidia.com/gpu`, `cpu`, and `memory`, and ResourceFlavors that map those resources to node labels or taints. A cohort can allow ClusterQueues to borrow unused quota from each other.

A LocalQueue is namespaced. Tenant Jobs and training workloads submit to a LocalQueue. The LocalQueue points at one ClusterQueue. Users never write ClusterQueue objects. Platform operators own ClusterQueue quota. Namespace owners own LocalQueue names and which ClusterQueue they bind to.

Admission flow:

1. A Job or workload custom resource is created in a namespace.
2. Kueue associates it with the LocalQueue named on the workload.
3. The LocalQueue forwards the request to its ClusterQueue.
4. The ClusterQueue admits the workload only when quota and AdmissionChecks pass.
5. After admission, Kueue unsuspends the Job or sets the admission gate so pods can be created.

## AdmissionCheck

An AdmissionCheck adds a condition that quota alone cannot express. Common checks include provisioning extra GPU nodes, waiting for a MultiKueue remote cluster, or confirming that a dataset snapshot is present. The ClusterQueue references AdmissionCheck objects. A workload stays pending in the queue until every referenced check reports Ready.

AdmissionCheck is distinct from ResourceFlavor. Flavor selects where quota lives. AdmissionCheck decides whether an external precondition is satisfied.

## Gang scheduling and all-or-nothing admission

Distributed GPU training needs every worker at once. Partial admission wastes quota: three of four workers start, the fourth stays pending, and the job makes no progress. Kueue models this as all-or-nothing admission for a workload that requests a full gang of pods.

Configure the training operator or Job so the workload declares the full replica count and GPU request up front. Kueue admits the workload only when the ClusterQueue can reserve quota for the entire gang. If quota is short, the whole workload waits. After admission, pods still need the kube-scheduler to place them. `waitForPodsReady` can requeue a workload whose pods fail to become Ready, which recovers from topology or taint mistakes without holding quota forever.

## Practical GPU quota notes

Count GPUs as an integer extended resource. Do not mix time-sliced GPU quota and exclusive GPU quota in the same flavor unless the device plugin configuration matches. Preemption inside a ClusterQueue can reclaim quota from lower priority workloads. Borrowing within a cohort should stay bounded so one tenant cannot drain the shared GPU pool.
