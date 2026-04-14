# Design

## Problem

Some Kubernetes clusters are directly reachable from the local machine. Others
need local connectivity first, such as an SSH SOCKS5 tunnel through a jumpbox or
a VPN connection.

The goal is to keep using local `kubectl` tooling while preserving an important
safety property: access to a cluster should only work after an explicit
activation command for that cluster.

```bash
scripts/kxup <context>
```

That command deliberately prepares connectivity and then enters the Kubernetes
context in the current shell session. Network backends may require interactive
authentication, such as a hardware key touch for SSH.

## Goals

- Set up a shell session for a cluster with one explicit command.
- Support at least `direct`, `manual`, `ssh-socks5`, and `vpn` connectivity.
- Keep per-cluster connectivity config readable and versionable.
- Avoid global proxy environment variables where kubeconfig-local proxy config
  is sufficient.
- Warn before destructive actions, especially VPN disconnects.
- Track whether this tool started a tunnel or VPN before trying to stop it.
- Keep the tool small enough to inspect and debug.
- Prefer per-shell Kubernetes context isolation where the underlying networking
  allows it.

## Non-Goals

- No daemon.
- No long-running controller.
- No custom Kubernetes client.
- No full process supervisor beyond using `autossh` for SSH tunnel resilience.
- No kubie hooks for connectivity lifecycle.
- No automatic VPN teardown until ownership and dependency rules are explicit.
- No team-wide packaging story yet. That comes after the local workflow works.

## Chosen Shape

Use `kubie` for Kubernetes context/session behavior and a small Python utility
for network lifecycle.

`kubie` currently handles:

- context selection
- per-shell isolation
- split kubeconfig loading

Other tools with similar explicit session/context behavior may be possible
later. The connectivity model should not depend on kubie-specific hooks or
internals.

`kxup` handles:

- YAML config loading and validation
- direct connectivity checks
- ordered connectivity path selection
- manual connectivity precondition checks
- SSH SOCKS5 tunnel start/status
- VPN status/start/stop through command-based backends
- ownership state under a local state directory
- safety prompts

The default workflow is intentionally explicit:

```bash
scripts/kxup "$context"
```

The repo-local `scripts/kxup` helper runs `kxup up` and then `kubie ctx`.
This is different from hiding activation in a hook: the user explicitly asked
to activate that context.

## Why Python Instead Of Shell

The first idea was a sourceable shell framework with Bash associative arrays.
That can work for a very small fixed setup, but the lifecycle rules get awkward
quickly:

- YAML or structured config parsing
- process and port ownership tracking
- prompts before disconnecting VPNs
- different VPN backends
- safe command construction
- test coverage without actually starting network processes

Python keeps those parts straightforward while still staying lightweight. Shell
remains useful as a thin wrapper for the user-facing `kxup` command.

If packaging becomes the main problem later, the likely migration path is a
small compiled CLI in Go or Rust, not a rewrite to shell.

## Why Kubie

`kubie` is a good fit because it already solves a separate problem: switching
Kubernetes contexts without globally mutating every terminal that shares the
same kubeconfig.

It also supports split kubeconfig files, which lets the repo keep one
kubeconfig per cluster:

```yaml
configs:
  include:
    - /path/to/repo/kubeconfigs/*.yaml
```

Kubie hooks are intentionally out of scope for now. Connectivity activation
should happen through the explicit `kxup <context>` command, not as a side
effect of generic context switching.

## Connectivity Types

### direct

No network setup is required. The explicit activation step validates config and
then allows kubie to switch context.

### manual

Network setup is deliberately outside the tool, but the tool checks a
configured precondition before switching context. This is useful as an escape
hatch, not as the primary model for clusters where the tool can choose between
direct and VPN paths.

### ssh-socks5

The cluster kubeconfig contains a `proxy-url` pointing at a local SOCKS5 port:

```yaml
clusters:
  - name: prod-via-bastion
    cluster:
      server: https://kubernetes.internal.example.com:6443
      proxy-url: socks5://127.0.0.1:1080
```

`kxup up <context>` starts the local SOCKS5 listener with `autossh` when
needed:

```bash
autossh -M 0 -f -N -D 127.0.0.1:1080 -o ExitOnForwardFailure=yes ops@jumpbox.example.com
```

### vpn

The first VPN backend is command-based. The config provides `status`, `up`, and
optionally `down` commands:

```yaml
vpn:
  backend: command
  profile: corp-prod
  status: "nmcli connection show --active | grep -q '^corp-prod '"
  up: "nmcli connection up corp-prod"
  down: "nmcli connection down corp-prod"
  disconnect_policy: prompt
```

This is intentionally generic until the real VPN client and lifecycle behavior
are clear.

Some VPN profiles may be mutually exclusive. The tool should model that
explicitly before it ever attempts to switch or disconnect a VPN on the user's
behalf.
