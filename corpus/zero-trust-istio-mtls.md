---
id: zero-trust-istio-mtls
title: Zero trust Istio mTLS with SPIFFE identity
source_url: https://docs.platform.example/security/zero-trust-istio-mtls
updated_at: "2026-01-22"
owner: security-platform
access: public
acl: ["public"]
---

# Zero trust Istio mTLS with SPIFFE identity

Inside the mesh, every hop authenticates the caller with mutual TLS. Network location is not identity. A packet from the cluster CIDR is not trusted until the peer certificate is verified.

## PeerAuthentication STRICT

Istio PeerAuthentication sets the mTLS mode for workloads. `PERMISSIVE` accepts both plaintext and mTLS, which is only a migration step. `STRICT` accepts only mTLS. A mesh-wide PeerAuthentication in the root namespace with `mode: STRICT` requires sidecars to present certificates on every inbound connection.

```yaml
apiVersion: security.istio.io/v1beta1
kind: PeerAuthentication
metadata:
  name: default
  namespace: istio-system
spec:
  mtls:
    mode: STRICT
```

Workloads without a sidecar cannot call STRICT services. Health checks from kubelets still need a documented exception, usually by port-level PERMISSIVE on the probe port or by using mesh redirect rules that leave probes untouched. Confirm probe success after switching to STRICT.

## SPIFFE identity

Istio issues workload certificates with SPIFFE identities of the form `spiffe://cluster.local/ns/<namespace>/sa/<serviceaccount>`. The identity is bound to the pod ServiceAccount, not to the pod IP. When a pod restarts, the IP changes and the SPIFFE identity stays the same if the ServiceAccount stays the same.

AuthorizationPolicy and telemetry should key off this identity. IP allow lists inside the mesh recreate the perimeter model that zero trust replaces.

## AuthorizationPolicy

PeerAuthentication proves who the caller is. AuthorizationPolicy decides whether that caller may invoke the method and path. Default-deny is the intended posture: create an AuthorizationPolicy that allows only listed principals, then add specific allows.

```yaml
apiVersion: security.istio.io/v1beta1
kind: AuthorizationPolicy
metadata:
  name: payments-allow
  namespace: payments
spec:
  selector:
    matchLabels:
      app: payments-api
  action: ALLOW
  rules:
    - from:
        - source:
            principals:
              - cluster.local/ns/checkout/sa/checkout-api
      to:
        - operation:
            methods: ["POST"]
            paths: ["/v1/charge"]
```

The principal string in AuthorizationPolicy omits the `spiffe://` prefix and uses `cluster.local/ns/.../sa/...`. A rule that names the wrong ServiceAccount denies the real client. Start in audit or dry-run where available, then enforce.

## Rollout order

Enable sidecar injection, confirm mTLS metrics show no unexpected plaintext, switch PeerAuthentication to STRICT, then tighten AuthorizationPolicy. Reversing that order causes outages that look like application bugs. Rotate mesh root certificates with the published overlapping trust window so STRICT workloads continue to verify peers during rotation.
