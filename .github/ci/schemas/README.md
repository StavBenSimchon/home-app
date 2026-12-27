# Kubernetes validation schemas

These files make chart validation deterministic and independent of remote schema downloads.

Sources pinned during vendoring:

- Core Kubernetes schemas: `yannh/kubernetes-json-schema` commit `d1c4696e4196b30341bd6831f1eaead0585ce936`, directory `v1.37.1-standalone-strict`.
- Gateway API and NGINX Gateway Fabric CRDs: `datreeio/CRDs-catalog` commit `b2fda0af6c83ddb67f0f3190d0170c5daac622e6`, files `gateway.networking.k8s.io/httproute_v1.json` and `gateway.nginx.org/proxysettingspolicy_v1alpha1.json`.

The local lookup template is:

```text
.github/ci/schemas/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json
```

Core `v1` resources are under `v1/`; grouped resources are under their API group directory. `LICENSE` contains the Apache License 2.0 text for the upstream Kubernetes schema content.
