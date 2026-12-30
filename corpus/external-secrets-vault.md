---
id: external-secrets-vault
title: External Secrets Operator sync from Vault KV v2
source_url: https://docs.platform.example/security/external-secrets-vault
updated_at: "2026-02-19"
owner: security-platform
access: public
acl: ["public"]
---

# External Secrets Operator sync from Vault KV v2

The External Secrets Operator copies secret values from an external store into Kubernetes Secrets. Applications keep reading native Secrets. Vault remains the source of truth.

## SecretStore and ClusterSecretStore

A SecretStore is namespaced. It holds the provider configuration and the credentials reference used to reach Vault. A ClusterSecretStore is cluster-scoped and can serve ExternalSecret objects in many namespaces. Use a ClusterSecretStore when the Vault auth method and mount layout are standardized. Use a namespaced SecretStore when a tenant must keep a separate Vault role.

The Vault provider block sets the server URL, the KV version, the mount path, and the auth method. For Kubernetes auth, the store references a ServiceAccount and a Vault role. NetworkPolicy and Vault listener TLS still apply. The operator does not bypass Vault policy.

## Vault KV v2

KV version 2 stores data under a path with version history. The operator must set `version: v2` on the Vault provider. Reads go to the data path, not the metadata path. A property in the ExternalSecret maps a key inside the KV object to a key in the Kubernetes Secret.

If the store is set to KV v1 while the mount is KV v2, sync fails with a path error. Confirm the mount version in Vault before creating ExternalSecret objects.

## ExternalSecret and refreshInterval

An ExternalSecret references a SecretStore or ClusterSecretStore, sets `refreshInterval`, and lists data mappings. The operator fetches remote keys on that interval and writes an owned Kubernetes Secret.

```yaml
apiVersion: external-secrets.io/v1beta1
kind: ExternalSecret
metadata:
  name: payments-db
spec:
  refreshInterval: 1h
  secretStoreRef:
    name: vault-backend
    kind: SecretStore
  target:
    name: payments-db
  data:
    - secretKey: password
      remoteRef:
        key: kv/data/payments/db
        property: password
```

`refreshInterval` controls how quickly a Vault rotation appears in the cluster. A shorter interval increases Vault read load. A longer interval leaves rotated credentials stale in pods that do not reload Secrets. Pair rotation with a rolling restart or a reloader when the process reads the Secret only at boot.

`creationPolicy: Owner` lets the operator create and delete the target Secret. `deletionPolicy: Retain` keeps the Kubernetes Secret if the ExternalSecret is removed, which avoids accidental outages during GitOps prune.

## Failure behavior

If Vault is unreachable, the operator keeps the last successfully synced Secret and marks the ExternalSecret NotReady. Applications continue with the previous value. Alert on the ExternalSecret Ready condition and on Secret age versus `refreshInterval`. Do not delete the target Secret to force a refresh. Fix auth, policy, or the remote path, then wait for the next sync or annotate a reconcile.
