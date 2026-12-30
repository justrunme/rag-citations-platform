---
id: gitops-argocd-drift
title: Argo CD GitOps drift, selfHeal, prune, and ApplicationSet
source_url: https://docs.platform.example/delivery/gitops-argocd-drift
updated_at: "2026-03-09"
owner: platform-delivery
access: public
acl: ["public"]
---

# Argo CD GitOps drift, selfHeal, prune, and ApplicationSet

Argo CD reconciles live cluster state to the desired state stored in Git. Drift is any live difference: a manual kubectl edit, a mutating webhook side effect that is not ignored, or a resource deleted in Git but left in the cluster.

## selfHeal and prune

Automated sync has two independent switches. `selfHeal` reapplies Git state when live objects drift. Without `selfHeal`, Argo CD reports OutOfSync and waits for a manual sync. `prune` deletes cluster resources that are no longer present in Git. Without `prune`, removed manifests stay live and continue to serve traffic or consume quota.

A safe production default is automated sync with `selfHeal: true` and `prune: true`, plus `prunePropagationPolicy` set so dependent objects are garbage-collected. Disable prune only for namespaces that still hold break-glass objects created outside Git, and track that exception.

Ignore differences for fields owned by controllers, such as replica counts written by HPA or caBundle values written by cert-manager. Ignoring those fields prevents a selfHeal loop. Do not ignore application image tags. Image drift is a real delivery failure.

## ApplicationSet generators

An ApplicationSet stamps many Application objects from a generator. List generators enumerate explicit clusters or tenants. Cluster generators select cluster Secrets by label. Git generators read directories or files from a repository. Matrix generators combine two generators, for example every cluster crossed with every service directory.

The ApplicationSet controller owns the generated Applications. Changing the generator input adds or removes Applications. Combined with prune on the ApplicationSet, a removed cluster directory deletes the Application and, if the Application itself has prune enabled, deletes the workload resources.

## Sync waves

Sync waves order resource application. The annotation `argocd.argoproj.io/sync-wave` takes an integer. Lower waves run first. Typical order: namespaces and CRDs, then ConfigMaps and Secrets, then Deployments, then Ingress. A failed early wave stops later waves, which keeps a Deployment from starting before its Secret exists.

Hooks such as PreSync Jobs use waves as well. A schema migration Job in wave `-1` can finish before wave `0` workloads roll. Keep hooks idempotent. A retried sync reruns failed hooks.

## Drift response

When an Application stays OutOfSync after selfHeal, inspect the live diff. Repeated drift usually means a controller or a human is writing the same field Git owns. Move that field to the controller, or stop the manual edits. Do not disable selfHeal to hide the conflict.
