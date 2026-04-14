# Config

The prototype reads `clusters.yaml` by default.

Each entry under `contexts` is a friendly name passed to `scripts/kxup`. If the
real context inside the kubeconfig has a different name, set `kube_context`.

Each context has one or more connectivity paths. Paths are ordered: use the
first path that is already ready; otherwise try paths in order until one
succeeds.

## Corporate VPN

```yaml
contexts:
  corp-dev:
    kubeconfig: ~/.kube/corp-dev-config
    kube_context: corp-dev
    description: "Corporate dev cluster; API is reachable only after the VPN is active"
    connectivity:
      paths:
        - name: vpn
          type: vpn
          backend: command
          profile: corp-dev-vpn
          status: "nmcli connection show --active | grep -q '^corp-dev-vpn '"
          up: "nmcli connection up corp-dev-vpn"
          down: "nmcli connection down corp-dev-vpn"
          disconnect_policy: prompt
```

`disconnect_policy` is currently:

- `prompt`: ask before disconnecting
- `never`: refuse to disconnect from `kxup down`

The tool also refuses to disconnect if it has no state showing that it started
the VPN.

## Lab Fallback

This is one logical cluster with multiple network paths. Direct local-network
access is preferred; VPN is used only when the direct check is not ready.

```yaml
contexts:
  lab:
    kubeconfig: ~/.kube/lab-config
    kube_context: lab
    description: "Lab cluster; reachable from the local network or via VPN"
    connectivity:
      paths:
        - name: local-network
          type: direct
          check: "curl -sk --connect-timeout 1 https://lab-api.internal.example.com:6443/readyz >/dev/null"

        - name: vpn
          type: vpn
          backend: command
          profile: lab-vpn
          status: "nmcli connection show --active | grep -q '^lab-vpn '"
          up: "nmcli connection up lab-vpn"
          down: "nmcli connection down lab-vpn"
          disconnect_policy: prompt
```

## SSH SOCKS5

```yaml
contexts:
  prod-via-bastion:
    kubeconfig: ./kubeconfigs/prod-via-bastion.yaml
    kube_context: prod-via-bastion
    description: "Prod via SSH SOCKS5 through jumpbox"
    connectivity:
      paths:
        - name: bastion
          type: ssh-socks5
          listen: 127.0.0.1:1080
          ssh_host: jumpbox.example.com
          ssh_user: ops
          identity_file: ~/.ssh/id_ed25519
          extra_ssh_args:
            - -o
            - ServerAliveInterval=30
```

The matching kubeconfig should set:

```yaml
proxy-url: socks5://127.0.0.1:1080
```

This keeps proxying scoped to that Kubernetes cluster instead of using global
`HTTPS_PROXY` or `HTTP_PROXY` environment variables.

## Manual Path

Use `manual` when this tool should not start networking itself, but should still
make the precondition explicit.

```yaml
paths:
  - name: lab-switch
    type: manual
    check: "curl -sk --connect-timeout 1 https://lab-api.example.com:6443/readyz >/dev/null"
    instructions: "Connect to the lab switch, then run scripts/kxup lab again."
```

Manual paths are not the primary model for clusters where direct and VPN can
be represented as separate fallback paths.

## Paths

Relative kubeconfig paths are resolved relative to the config file, not the
current working directory.

The repo-local default state directory is:

```text
.state/kxup/
```

Later, installed usage can move state to:

```text
~/.local/state/kxup/
```
