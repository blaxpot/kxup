# Roadmap

## Phase 1: Repo-Local Prototype

Current scope:

- `clusters.yaml`
- `kxup/cli.py`
- `scripts/kxup`
- `list`, `status`, `up`, `down`, `doctor`
- `direct`
- `ssh-socks5`
- command-based `vpn`
- ordered `connectivity.paths` with first-ready behavior
- unit tests for config and command behavior

## Phase 2: Real Local Use

- Add real kubeconfig files under `kubeconfigs/`.
- Replace example hostnames and VPN commands in `clusters.yaml`.
- Configure `kubie` to load the repo-local kubeconfig directory.
- Use the explicit one-command flow first: `scripts/kxup <context>`.
- Run `doctor` for each real context.
- Confirm `kubectl get ns` works for direct, tunnel, and VPN contexts.
- Confirm whether `kubectl exec`, `attach`, and `port-forward` work through the
  SOCKS5 tunnel in the real environment.

## Phase 3: Safer Lifecycle Management

- Track tunnel PIDs or use a dedicated PID file.
- Implement `ssh-socks5 down` only when the tunnel is known to be owned by this
  tool.
- Detect local port conflicts and distinguish owned tunnel from unrelated
  process.
- Add config for VPN exclusivity groups before any automated VPN switching.
- Detect shared VPN profiles before disconnecting.

## Phase 4: Session Tool Boundaries

The current target session tool is kubie. kxup uses `kubie ctx <context>` after
connectivity activation succeeds.

Do not use kubie hooks for connectivity lifecycle. Future work may evaluate
other explicit session/context tools, but that should not add hidden activation
side effects.

## Phase 5: Install Layout

Move or symlink the working pieces into a normal local layout:

```text
~/.kube/kxup/clusters.yaml
~/.kube/kxup/kubeconfigs/*.yaml
~/.local/state/kxup/
~/bin/kxup
```

At that point, add packaging helpers if useful.
