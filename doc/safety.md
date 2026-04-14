# Safety Model

The tool should preserve a useful property of the current manual workflow:
cluster access only works after the user deliberately activates access for that
cluster.

## Principles

- Connectivity activation is explicit. Running `kxup <context>` is an activation
  command, not a passive context switch.
- Authentication prompts from network backends are expected. For example, SSH
  tunnel setup may require a hardware key touch.
- Some preconditions may remain manual when they are intentionally outside the
  tool's control.
- Per-shell Kubernetes context isolation is useful, but it does not remove the
  need for explicit network activation.
- VPNs are treated as shared machine state, not per-shell state. Some VPN
  profiles may be mutually exclusive.
- Disconnecting a VPN is destructive enough to require either a prompt or an
  explicit policy.
- The tool should only stop connectivity that it knows it started.
- Hooks must not hide important side effects. The current design does not use
  kubie hooks for connectivity lifecycle.

## Default Workflow

Use one command:

```bash
scripts/kxup <context>
```

That command activates the required connectivity and then switches the current
shell's Kubernetes context.

## Debugging Commands

The underlying operations remain available when you want to inspect or debug a
cluster without switching context:

```bash
python3 kxup/cli.py up <context>
python3 kxup/cli.py check <context>
python3 kxup/cli.py status
```
