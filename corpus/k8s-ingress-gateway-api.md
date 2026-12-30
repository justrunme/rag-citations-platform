---
id: k8s-ingress-gateway-api
title: Ingress and Gateway API north-south traffic
source_url: https://docs.platform.example/network/k8s-ingress-gateway-api
updated_at: "2026-04-07"
owner: platform-sre
access: public
acl: ["public"]
---

# Ingress and Gateway API north-south traffic

North-south traffic enters the cluster through an Ingress controller or a Gateway API implementation. Both terminate TLS and route HTTP to Services. Gateway API is the successor model with separate Gateway, HTTPRoute, and policy objects.

## Ingress hosts, paths, and TLS

An Ingress lists hosts and paths and names a backend Service port. TLS secrets must exist in the same namespace as the Ingress. cert-manager can write those secrets from a Certificate resource. Path matching differs by controller. Confirm whether the implementation uses Prefix or Exact matching before relying on a catch-all path.

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: web
spec:
  ingressClassName: nginx
  rules:
    - host: web.example
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: web
                port:
                  number: 80
```

## Gateway, HTTPRoute, and reference grants

A GatewayClass names the controller. A Gateway binds listeners, hostnames, and TLS. An HTTPRoute attaches to a Gateway and sends matching requests to Services. Cross-namespace backend references require a ReferenceGrant. This split lets platform teams own the Gateway while application teams own HTTPRoute objects.

Prefer Gateway API for new clusters. Keep Ingress only where a controller or policy still requires it. After a cutover, verify certificate renewal, HTTP to HTTPS redirects, and that readiness-failing Pods leave the route backends.
