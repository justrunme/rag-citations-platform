---
id: k8s-coredns-discovery
title: CoreDNS and Kubernetes Service discovery
source_url: https://docs.platform.example/network/k8s-coredns-discovery
updated_at: "2026-04-09"
owner: platform-sre
access: public
acl: ["public"]
---

# CoreDNS and Kubernetes Service discovery

Cluster DNS resolves Service names to ClusterIPs or to Pod IPs for headless Services. CoreDNS is the default cluster DNS implementation. Workloads should call Services by DNS name, not by ClusterIP.

## Service DNS names

A Service `web` in namespace `shop` is reachable as `web.shop.svc.cluster.local`. Inside the same namespace, `web` is enough. `ndots` in Pod `resolv.conf` causes short names to be searched through the cluster domain list first. High `ndots` values add lookup latency. Set a fully qualified name with a trailing dot when a process makes many external lookups.

Headless Services set `clusterIP: None`. DNS then returns Pod A records. StatefulSet clients use names such as `db-0.db.shop.svc.cluster.local`.

## CoreDNS Corefile and failure modes

The CoreDNS Corefile in the `coredns` ConfigMap loads the `kubernetes` plugin, `forward` for upstream resolvers, and `cache`. A broken Corefile or too few CoreDNS replicas causes cluster-wide timeouts. Pods then fail readiness checks that depend on downstream Services even when those Services are healthy.

NetworkPolicy that denies DNS egress on port 53 breaks discovery. Allow UDP and TCP 53 to kube-system or to the kube-dns Service. After a DNS incident, confirm CoreDNS Pods are Ready, the kube-dns Service has endpoints, and a debug Pod can resolve `kubernetes.default.svc.cluster.local`.
