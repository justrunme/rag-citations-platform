---
id: k8s-network-policies
title: Kubernetes NetworkPolicy ingress and egress isolation
source_url: https://docs.platform.example/network/k8s-network-policies
updated_at: "2026-04-03"
owner: platform-sre
access: public
acl: ["public"]
---

# Kubernetes NetworkPolicy ingress and egress isolation

A NetworkPolicy selects Pods and then allows only the listed ingress and egress flows. The CNI plugin must enforce NetworkPolicy. Without a supporting CNI, the objects exist and traffic stays open.

## Default deny then explicit allow

An empty `podSelector` with `policyTypes: ["Ingress"]` and no ingress rules denies all inbound traffic to Pods in the namespace. Add the same pattern for Egress to deny outbound traffic. Platform namespaces should start from default deny and then allow DNS, the API endpoints the workload needs, and labeled client Pods.

```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: default-deny
spec:
  podSelector: {}
  policyTypes:
    - Ingress
    - Egress
```

## Ingress from namespaces and Pods

Ingress rules combine `from` peers and `ports`. A peer can be a `podSelector`, a `namespaceSelector`, or an `ipBlock`. When both selectors appear in one `from` entry, the source must match both. Separate list entries are ORed.

Allow ingress on the application port from an ingress controller namespace or from client Pods labeled `app: rag-citations-client`. Do not allow the whole cluster CIDR unless the service is intentionally public inside the cluster.

## Egress to DNS and dependencies

Most workloads need UDP and TCP port 53 to cluster DNS. Restrict DNS egress to the `kube-system` namespace or to the DNS Service CIDR used by the cluster. Then allow egress to databases, queues, and identity providers on their ports. A policy that allows all egress makes ingress isolation incomplete, because a compromised Pod can still call out.

NetworkPolicy is additive. The resulting allow set is the union of all policies that select a Pod. Review overlapping policies after each change. Log denied flows if the CNI supports it, and confirm that health checks from the kubelet still reach the Pod because kubelet probes are node-local and are not governed by NetworkPolicy in the same way as Pod-to-Pod traffic.
