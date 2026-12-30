---
id: k8s-rbac-least-privilege
title: Kubernetes RBAC least privilege with Roles and RoleBindings
source_url: https://docs.platform.example/security/k8s-rbac-least-privilege
updated_at: "2026-04-04"
owner: security-platform
access: public
acl: ["public"]
---

# Kubernetes RBAC least privilege with Roles and RoleBindings

Kubernetes RBAC authorizes API requests after authentication. A Role or ClusterRole lists allowed verbs on resources. A RoleBinding or ClusterRoleBinding attaches that rule set to users, groups, or ServiceAccounts.

## Namespaced Roles versus ClusterRoles

A Role is limited to one namespace. Use a Role for tenant operators who manage Deployments, Services, and ConfigMaps in their namespace. A ClusterRole can grant cluster-scoped resources such as Nodes and PersistentVolumes, or it can be bound inside one namespace through a RoleBinding.

Avoid binding `cluster-admin` to human users or workload ServiceAccounts. Create a dedicated ClusterRole with the verbs the controller actually calls. Read verbs are `get`, `list`, and `watch`. Write verbs are `create`, `update`, `patch`, and `delete`. Split read and write Roles when a dashboard only needs to list objects.

## ServiceAccount tokens and least privilege

Every Pod should use a named ServiceAccount, not the namespace `default` account. Disable automount of the API token when the process never calls the Kubernetes API:

```yaml
automountServiceAccountToken: false
```

When the token is required, bind only the Role that matches the controller. An operator that reconciles Certificates does not need `secrets` write access in every namespace unless that is part of its contract. Use `resourceNames` when a Role should touch one ConfigMap or Secret.

## Aggregation and review

Built-in ClusterRoles such as `view`, `edit`, and `admin` are aggregated. Adding a custom resource to those roles requires the aggregation labels. After a RoleBinding change, test with `kubectl auth can-i` as the target subject. Review unused bindings on a schedule. A ServiceAccount that has not called the API in months should lose write verbs first.
