# Kubeconfigs

Place one kubeconfig per cluster in this directory during local development.

For SOCKS5 tunnel contexts, set the cluster proxy URL in the kubeconfig:

```yaml
clusters:
  - name: prod-via-bastion
    cluster:
      server: https://kubernetes.internal.example.com:6443
      proxy-url: socks5://127.0.0.1:1080
```

