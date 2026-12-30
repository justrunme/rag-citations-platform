---
id: cert-manager-rotation
title: cert-manager certificate rotation with ClusterIssuer
source_url: https://docs.platform.example/security/cert-manager-rotation
updated_at: "2026-03-04"
owner: security-platform
access: public
acl: ["public"]
---

# cert-manager certificate rotation with ClusterIssuer

cert-manager issues and renews TLS certificates inside the cluster. Workloads mount the resulting Secret. Rotation is automatic when the Certificate resource is configured with a duration and a renewal window.

## Issuer and ClusterIssuer

An Issuer is namespaced and can only sign Certificate requests in that namespace. A ClusterIssuer is cluster-scoped. Platform ingress, webhook, and mesh certificates usually reference a ClusterIssuer so each namespace does not copy ACME or CA credentials.

A Certificate names the DNS identities, the Secret to write, the issuer reference, `duration`, and `renewBefore`. The issuer reference must set `kind: ClusterIssuer` when the signer is cluster-scoped. A mismatch leaves the Certificate in a NotReady state and the Secret is never written.

## renewBefore and duration

`duration` is the requested lifetime of the issued certificate. `renewBefore` is how long before expiry cert-manager starts renewal. If `duration` is 2160h (90 days) and `renewBefore` is 360h (15 days), renewal begins 15 days before expiry.

`renewBefore` must be shorter than `duration`. If `renewBefore` is omitted, cert-manager uses a default renewal window, which may be too short for slow ACME challenges or too long for short-lived internal certificates. Set both fields explicitly for platform certificates.

## Secret rotation

On successful issuance or renewal, cert-manager writes `tls.crt`, `tls.key`, and usually `ca.crt` into the target Secret. The Secret name stays stable. Consumers that watch the Secret, or that remount it, pick up the new key pair. Processes that read the certificate only at startup must reload or restart. Ingress controllers and service mesh sidecars typically watch Secrets and rotate without a full rollout.

Private key rotation is controlled by `spec.privateKey.rotationPolicy`. `Never` reuses the existing key on renewal. `Always` generates a new private key on every renewal. Use `Always` when a compromised key must not survive the next rotation. Use `Never` only when a downstream system pins the public key, which is rare inside the cluster.

Failed renewal does not delete the current Secret. The old certificate remains until it expires. Alert on Certificate Ready condition and on time-to-expiry, not only on issuance errors.

## Operational checks

Confirm the ClusterIssuer Ready condition before creating Certificates. After rotation, compare the Secret resourceVersion and the certificate serial number. For webhook certificates, verify the API server can still call the webhook after the new Secret is mounted.
