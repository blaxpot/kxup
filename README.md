# kxup

Status: experimental prototype.

`kxup` helps make Kubernetes access deliberate and session-scoped when clusters
need different network paths. The goal is to run one explicit command for a
cluster, let the tool prepare the required connectivity path, and then enter a
kubie context for local `kubectl` work. Plain `kubectl` can remain unconfigured
by default, so access to a real cluster only works after choosing that cluster
intentionally.

The default workflow is a single explicit activation command:

```bash
scripts/kxup <context>
```

`scripts/kxup` prepares access for a named context and then enters that context
with `kubie`. This is expected to involve explicit user auth when the network
backend requires it, such as a hardware key touch for SSH.

`kubie` remains responsible for Kubernetes context/session behavior. The
repo-local `kxup` utility is responsible for network lifecycle:

- `direct`: validate config only
- `ssh-socks5`: start an `autossh` SOCKS5 tunnel
- `vpn`: run configured status/up/down commands with prompt-safe disconnects

## Dependencies

- Python 3
- PyYAML
- kubie
- autossh, for `ssh-socks5` paths
- any VPN client used by command-backed `vpn` paths

## Commands

```bash
python3 kxup/cli.py list
python3 kxup/cli.py status
python3 kxup/cli.py up dev
python3 kxup/cli.py check dev
python3 kxup/cli.py kube-context dev
python3 kxup/cli.py doctor prod-via-bastion
python3 kxup/cli.py down corp-prod
```

The repo-local command is:

```bash
scripts/kxup dev
```

It runs `python3 kxup/cli.py up <context>` and then `kubie ctx <context>`.

## Config

Copy `clusters.example.yaml` to `clusters.yaml` while prototyping.
`clusters.yaml` is ignored because it may contain private hostnames, VPN
commands, and local kubeconfig paths.

For `kubie`, point it at the split kubeconfig directory:

```yaml
configs:
  include:
    - /path/to/this/repo/kubeconfigs/*.yaml
```

After the flow is proven, the same files can move to `~/.kube/kxup`, state can
move to `~/.local/state/kxup`, and `scripts/kxup` can move or symlink into `~/bin`.

## Design Docs

- [Design](doc/design.md)
- [Safety Model](doc/safety.md)
- [Config](doc/config.md)
- [Roadmap](doc/roadmap.md)

## Acknowledgements

This project is being designed and developed with assistance from OpenAI Codex.
