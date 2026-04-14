from __future__ import annotations

import argparse
import dataclasses
import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = REPO_ROOT / "clusters.yaml"
DEFAULT_STATE_DIR = REPO_ROOT / ".state" / "kxup"


class ConfigError(Exception):
    pass


@dataclasses.dataclass(frozen=True)
class PathConfig:
    name: str
    type: str
    data: dict[str, Any] = dataclasses.field(default_factory=dict)


@dataclasses.dataclass(frozen=True)
class ContextConfig:
    name: str
    kubeconfig: Path
    kube_context: str = ""
    description: str = ""
    paths: tuple[PathConfig, ...] = ()
    auto_stop: bool = False


def expand_path(value: str | os.PathLike[str]) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(str(value))))


def resolve_config_path(config_path: Path, value: str | os.PathLike[str]) -> Path:
    expanded = expand_path(value)
    if expanded.is_absolute():
        return expanded
    return config_path.parent / expanded


def load_config(path: Path) -> dict[str, ContextConfig]:
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")

    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}

    contexts = raw.get("contexts")
    if not isinstance(contexts, dict):
        raise ConfigError("Config must contain a top-level 'contexts' mapping")

    parsed: dict[str, ContextConfig] = {}
    for name, data in contexts.items():
        if not isinstance(data, dict):
            raise ConfigError(f"Context {name!r} must be a mapping")

        kubeconfig = data.get("kubeconfig")
        if not kubeconfig:
            raise ConfigError(f"Context {name!r} is missing kubeconfig")

        connectivity = data.get("connectivity")
        if connectivity:
            if not isinstance(connectivity, dict):
                raise ConfigError(f"Context {name!r} connectivity must be a mapping")
            raw_paths = connectivity.get("paths")
            if not isinstance(raw_paths, list) or not raw_paths:
                raise ConfigError(f"Context {name!r} connectivity.paths must be a non-empty list")
        else:
            legacy_type = data.get("type")
            if legacy_type not in {"direct", "manual", "ssh-socks5", "vpn"}:
                raise ConfigError(
                    f"Context {name!r} has unsupported type {legacy_type!r}; "
                    "expected direct, manual, ssh-socks5, or vpn"
                )
            raw_path = {
                "name": str(legacy_type),
                "type": legacy_type,
            }
            for key in ("manual", "socks5", "vpn"):
                if data.get(key):
                    raw_path.update(dict(data[key]))
            raw_paths = [raw_path]

        paths: list[PathConfig] = []
        for index, raw_path in enumerate(raw_paths, start=1):
            if not isinstance(raw_path, dict):
                raise ConfigError(f"Context {name!r} path #{index} must be a mapping")
            path_type = raw_path.get("type")
            if path_type not in {"direct", "manual", "ssh-socks5", "vpn"}:
                raise ConfigError(
                    f"Context {name!r} path #{index} has unsupported type {path_type!r}"
                )
            path_name = str(raw_path.get("name") or path_type)
            path_data = {k: v for k, v in raw_path.items() if k not in {"name", "type"}}
            paths.append(PathConfig(name=path_name, type=str(path_type), data=path_data))

        parsed[str(name)] = ContextConfig(
            name=str(name),
            kubeconfig=resolve_config_path(path, kubeconfig),
            kube_context=str(data.get("kube_context") or name),
            description=str(data.get("description") or ""),
            paths=tuple(paths),
            auto_stop=bool(data.get("auto_stop", False)),
        )

    return parsed


def ensure_state_dir(state_dir: Path) -> None:
    (state_dir / "tunnels").mkdir(parents=True, exist_ok=True)
    (state_dir / "vpn").mkdir(parents=True, exist_ok=True)


def state_file(state_dir: Path, context: str, kind: str) -> Path:
    return state_dir / kind / f"{context}.json"


def write_state(state_dir: Path, context: str, kind: str, data: dict[str, Any]) -> None:
    ensure_state_dir(state_dir)
    state_file(state_dir, context, kind).write_text(
        json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def read_state(state_dir: Path, context: str, kind: str) -> dict[str, Any] | None:
    path = state_file(state_dir, context, kind)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def remove_state(state_dir: Path, context: str, kind: str) -> None:
    path = state_file(state_dir, context, kind)
    if path.exists():
        path.unlink()


def parse_host_port(value: str) -> tuple[str, int]:
    host, sep, port = value.rpartition(":")
    if not sep or not host or not port.isdigit():
        raise ConfigError(f"Expected listen address like 127.0.0.1:1080, got {value!r}")
    return host, int(port)


def port_is_open(host: str, port: int) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.3)
            return sock.connect_ex((host, port)) == 0
    except OSError:
        return False


def run_command(command: list[str], dry_run: bool) -> subprocess.CompletedProcess[str]:
    if dry_run:
        print("+ " + " ".join(command))
        return subprocess.CompletedProcess(command, 0, "", "")
    return subprocess.run(command, check=False, text=True)


def command_status(command: str) -> bool:
    return (
        subprocess.run(
            command,
            shell=True,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
        == 0
    )


def display_name(ctx: ContextConfig, path: PathConfig) -> str:
    return f"{ctx.name}/{path.name}"


def check_shell_status(command: str | None) -> bool:
    return command_status(str(command)) if command else True


def ensure_direct(ctx: ContextConfig, path: PathConfig, _: Path, dry_run: bool) -> int:
    check = path.data.get("check")
    if dry_run:
        if check:
            print("+ sh -c " + repr(str(check)))
            print(f"{display_name(ctx, path)}: would check direct connectivity")
        else:
            print(f"{display_name(ctx, path)}: direct connectivity; nothing to start")
        return 0
    if check and not command_status(str(check)):
        print(f"{display_name(ctx, path)}: direct connectivity check failed", file=sys.stderr)
        return 1
    print(f"{display_name(ctx, path)}: direct connectivity is ready")
    return 0


def ensure_manual(ctx: ContextConfig, path: PathConfig, _: Path, dry_run: bool) -> int:
    status = path.data.get("check") or path.data.get("status")
    if not status:
        print(f"{display_name(ctx, path)}: manual connectivity; no status command configured")
        return 0

    if dry_run:
        print("+ sh -c " + repr(str(status)))
        print(f"{display_name(ctx, path)}: would check manual connectivity")
        return 0

    if command_status(str(status)):
        print(f"{display_name(ctx, path)}: manual connectivity precondition is satisfied")
        return 0

    instructions = path.data.get("instructions")
    if instructions:
        print(str(instructions), file=sys.stderr)
    else:
        print(
            f"{display_name(ctx, path)}: manual connectivity precondition is not satisfied",
            file=sys.stderr,
        )
    return 1


def ensure_socks5(ctx: ContextConfig, path: PathConfig, state_dir: Path, dry_run: bool) -> int:
    socks = path.data
    listen = socks.get("listen")
    ssh_host = socks.get("ssh_host")
    ssh_user = socks.get("ssh_user")
    if not listen or not ssh_host:
        raise ConfigError(
            f"Context {ctx.name!r} path {path.name!r} requires listen and ssh_host"
        )

    host, port = parse_host_port(str(listen))
    if port_is_open(host, port):
        print(f"{display_name(ctx, path)}: SOCKS5 tunnel already listening on {listen}")
        return 0

    autossh = shutil.which("autossh") or "autossh"
    if autossh == "autossh" and not dry_run:
        raise ConfigError("autossh is required for ssh-socks5 contexts but was not found in PATH")

    target = f"{ssh_user}@{ssh_host}" if ssh_user else str(ssh_host)
    command = [
        autossh,
        "-M",
        "0",
        "-f",
        "-N",
        "-D",
        str(listen),
        "-o",
        "ExitOnForwardFailure=yes",
    ]
    identity = socks.get("identity_file")
    if identity:
        command.extend(["-i", str(expand_path(identity))])
    for arg in socks.get("extra_ssh_args") or []:
        command.append(str(arg))
    command.append(target)

    result = run_command(command, dry_run=dry_run)
    if result.returncode != 0:
        return result.returncode

    if not dry_run:
        write_state(
            state_dir,
            f"{ctx.name}-{path.name}",
            "tunnels",
            {"type": "ssh-socks5", "listen": str(listen), "target": target, "owned": True},
        )
        print(f"{display_name(ctx, path)}: started SOCKS5 tunnel on {listen}")
    else:
        print(f"{display_name(ctx, path)}: would start SOCKS5 tunnel on {listen}")
    return 0


def ensure_vpn(ctx: ContextConfig, path: PathConfig, state_dir: Path, dry_run: bool) -> int:
    vpn = path.data
    backend = vpn.get("backend")
    if backend != "command":
        raise ConfigError(
            f"Context {ctx.name!r} path {path.name!r} has backend={backend!r}; "
            "only 'command' is implemented"
        )

    status = vpn.get("status")
    up = vpn.get("up")
    if not status or not up:
        raise ConfigError(
            f"Context {ctx.name!r} path {path.name!r} requires status and up commands"
        )

    if dry_run:
        print("+ sh -c " + repr(str(status)))
        print("+ sh -c " + repr(str(up)))
        print(f"{display_name(ctx, path)}: would ensure VPN profile {vpn.get('profile', path.name)}")
        return 0

    if command_status(str(status)):
        print(f"{display_name(ctx, path)}: VPN is already active")
        return 0

    result = run_command(["sh", "-c", str(up)], dry_run=dry_run)
    if result.returncode != 0:
        return result.returncode

    write_state(
        state_dir,
        f"{ctx.name}-{path.name}",
        "vpn",
        {"type": "command", "profile": vpn.get("profile", path.name), "owned": True},
    )
    print(f"{display_name(ctx, path)}: started VPN profile {vpn.get('profile', path.name)}")
    return 0


def path_is_ready(ctx: ContextConfig, path: PathConfig) -> bool:
    if not ctx.kubeconfig.exists():
        return False
    if path.type == "direct":
        return check_shell_status(path.data.get("check"))
    if path.type == "manual":
        return check_shell_status(path.data.get("check") or path.data.get("status"))
    if path.type == "ssh-socks5":
        listen = str(path.data.get("listen", ""))
        try:
            host, port = parse_host_port(listen)
            return port_is_open(host, port)
        except ConfigError:
            return False
    if path.type == "vpn":
        status = path.data.get("status")
        return command_status(str(status)) if status else False
    raise AssertionError(f"unhandled path type {path.type}")


def first_ready_path(ctx: ContextConfig) -> PathConfig | None:
    for path in ctx.paths:
        if path_is_ready(ctx, path):
            return path
    return None


def ensure_path(ctx: ContextConfig, path: PathConfig, state_dir: Path, dry_run: bool) -> int:
    if path.type == "direct":
        return ensure_direct(ctx, path, state_dir, dry_run)
    if path.type == "manual":
        return ensure_manual(ctx, path, state_dir, dry_run)
    if path.type == "ssh-socks5":
        return ensure_socks5(ctx, path, state_dir, dry_run)
    if path.type == "vpn":
        return ensure_vpn(ctx, path, state_dir, dry_run)
    raise AssertionError(f"unhandled path type {path.type}")


def ensure_context(ctx: ContextConfig, state_dir: Path, dry_run: bool) -> int:
    if not ctx.kubeconfig.exists():
        print(f"{ctx.name}: kubeconfig does not exist: {ctx.kubeconfig}", file=sys.stderr)
        return 1
    ready_path = first_ready_path(ctx)
    if ready_path:
        print(f"{ctx.name}: using ready connectivity path {ready_path.name}")
        return 0
    last_result = 1
    for path in ctx.paths:
        last_result = ensure_path(ctx, path, state_dir, dry_run)
        if last_result == 0:
            return 0
    return last_result


def down_context(ctx: ContextConfig, state_dir: Path, dry_run: bool, yes: bool) -> int:
    result = 0
    for path in ctx.paths:
        if path.type in {"direct", "manual"}:
            print(f"{display_name(ctx, path)}: {path.type} connectivity; nothing to stop")
            continue

        state_name = f"{ctx.name}-{path.name}"
        if path.type == "ssh-socks5":
            state = read_state(state_dir, state_name, "tunnels")
            if not state:
                print(f"{display_name(ctx, path)}: no owned SOCKS5 tunnel state found")
                continue
            print(f"{display_name(ctx, path)}: tunnel was started by kxup; stop it manually for now")
            continue

        if path.type != "vpn":
            raise AssertionError(f"unhandled path type {path.type}")

        state = read_state(state_dir, state_name, "vpn")
        if not state:
            print(f"{display_name(ctx, path)}: no owned VPN state found; refusing to disconnect")
            continue

        policy = str(path.data.get("disconnect_policy", "prompt"))
        if policy == "never":
            print(f"{display_name(ctx, path)}: disconnect_policy=never; leaving VPN active")
            continue

        if policy == "prompt" and not yes:
            answer = input(f"Disconnect VPN for {display_name(ctx, path)}? [y/N] ")
            if answer.lower() not in {"y", "yes"}:
                print(f"{display_name(ctx, path)}: leaving VPN active")
                continue

        down = path.data.get("down")
        if not down:
            raise ConfigError(f"Context {ctx.name!r} path {path.name!r} requires down to disconnect")
        command_result = run_command(["sh", "-c", str(down)], dry_run=dry_run)
        result = command_result.returncode or result
        if command_result.returncode == 0:
            remove_state(state_dir, state_name, "vpn")
            print(f"{display_name(ctx, path)}: disconnected VPN")
    return result


def context_is_ready(ctx: ContextConfig) -> bool:
    return first_ready_path(ctx) is not None


def status_context(ctx: ContextConfig, state_dir: Path) -> str:
    parts: list[str] = []
    for path in ctx.paths:
        if path.type == "direct":
            parts.append(f"{path.name}=direct ready={path_is_ready(ctx, path)}")
        elif path.type == "manual":
            parts.append(f"{path.name}=manual ready={path_is_ready(ctx, path)}")
        elif path.type == "ssh-socks5":
            listen = str(path.data.get("listen", ""))
            owned = read_state(state_dir, f"{ctx.name}-{path.name}", "tunnels") is not None
            parts.append(f"{path.name}=socks5 listen={listen} active={path_is_ready(ctx, path)} owned={owned}")
        elif path.type == "vpn":
            owned = read_state(state_dir, f"{ctx.name}-{path.name}", "vpn") is not None
            parts.append(
                f"{path.name}=vpn profile={path.data.get('profile', path.name)} "
                f"active={path_is_ready(ctx, path)} owned={owned}"
            )
        else:
            raise AssertionError(f"unhandled path type {path.type}")
    return "; ".join(parts)


def doctor_context(ctx: ContextConfig) -> int:
    failures = 0
    if ctx.kubeconfig.exists():
        print(f"ok: kubeconfig {ctx.kubeconfig}")
    else:
        print(f"fail: kubeconfig missing: {ctx.kubeconfig}")
        failures += 1

    for path in ctx.paths:
        print(f"path {path.name}: {path.type}")
        if path.type == "ssh-socks5":
            if shutil.which("autossh"):
                print("ok: autossh found")
            else:
                print("fail: autossh not found")
                failures += 1
            listen = path.data.get("listen")
            if listen:
                host, port = parse_host_port(str(listen))
                print(f"ok: listen address {host}:{port}")
            else:
                print("fail: listen missing")
                failures += 1

        if path.type == "manual":
            if path.data.get("check") or path.data.get("status"):
                print("ok: manual check configured")
            else:
                print("ok: no manual check configured")

        if path.type == "vpn":
            for key in ("status", "up"):
                if path.data.get(key):
                    print(f"ok: vpn.{key} configured")
                else:
                    print(f"fail: vpn.{key} missing")
                    failures += 1

    return 1 if failures else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kxup")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE_DIR)
    parser.add_argument("--dry-run", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list")

    status = sub.add_parser("status")
    status.add_argument("context", nargs="?")

    up = sub.add_parser("up")
    up.add_argument("context")

    down = sub.add_parser("down")
    down.add_argument("context")
    down.add_argument("-y", "--yes", action="store_true")

    check = sub.add_parser("check")
    check.add_argument("context")

    doctor = sub.add_parser("doctor")
    doctor.add_argument("context")

    kube_context = sub.add_parser("kube-context")
    kube_context.add_argument("context")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        contexts = load_config(args.config)
        state_dir = expand_path(args.state_dir)

        if args.command == "list":
            for ctx in contexts.values():
                description = f" - {ctx.description}" if ctx.description else ""
                path_summary = ",".join(f"{path.name}:{path.type}" for path in ctx.paths)
                print(f"{ctx.name}\t{path_summary}{description}")
            return 0

        if getattr(args, "context", None) and args.context not in contexts:
            raise ConfigError(f"Unknown context {args.context!r}")

        if args.command == "status":
            selected = [contexts[args.context]] if args.context else contexts.values()
            for ctx in selected:
                print(f"{ctx.name}: {status_context(ctx, state_dir)}")
            return 0

        if args.command == "up":
            return ensure_context(contexts[args.context], state_dir, args.dry_run)

        if args.command == "down":
            return down_context(contexts[args.context], state_dir, args.dry_run, args.yes)

        if args.command == "check":
            ctx = contexts[args.context]
            if context_is_ready(ctx):
                print(f"{ctx.name}: connectivity is ready")
                return 0
            print(
                f"{ctx.name}: connectivity is not ready; run kxup up {ctx.name} first",
                file=sys.stderr,
            )
            return 1

        if args.command == "doctor":
            return doctor_context(contexts[args.context])

        if args.command == "kube-context":
            print(contexts[args.context].kube_context)
            return 0

        raise AssertionError(f"unhandled command {args.command}")
    except ConfigError as exc:
        print(f"kxup: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
