import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest import mock

from kxup import cli


class ConfigTests(unittest.TestCase):
    def test_load_config_parses_contexts(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "clusters.yaml"
            config.write_text(
                """
contexts:
  dev:
    kubeconfig: ./dev.yaml
    connectivity:
      paths:
        - name: local
          type: direct
  tunnel:
    kubeconfig: ./tunnel.yaml
    connectivity:
      paths:
        - name: bastion
          type: ssh-socks5
          listen: 127.0.0.1:1080
          ssh_host: jump
""",
                encoding="utf-8",
            )

            contexts = cli.load_config(config)

        self.assertEqual(contexts["dev"].paths[0].type, "direct")
        self.assertEqual(contexts["tunnel"].paths[0].data["ssh_host"], "jump")

    def test_load_config_rejects_unknown_type(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "clusters.yaml"
            config.write_text(
                """
contexts:
  bad:
    kubeconfig: ./bad.yaml
    connectivity:
      paths:
        - name: nope
          type: magic
""",
                encoding="utf-8",
            )

            with self.assertRaises(cli.ConfigError):
                cli.load_config(config)


class CommandTests(unittest.TestCase):
    def test_context_is_ready_for_direct_requires_kubeconfig(self):
        ctx = cli.ContextConfig(
            name="dev",
            kubeconfig=Path("/definitely/missing/kubeconfig.yaml"),
            paths=(cli.PathConfig(name="local", type="direct"),),
        )

        self.assertFalse(cli.context_is_ready(ctx))

    def test_ensure_context_fails_when_kubeconfig_missing(self):
        ctx = cli.ContextConfig(
            name="dev",
            kubeconfig=Path("/definitely/missing/kubeconfig.yaml"),
            paths=(cli.PathConfig(name="local", type="direct"),),
        )

        with redirect_stderr(StringIO()):
            result = cli.ensure_context(ctx, Path("/tmp/kxup-test-state"), dry_run=True)

        self.assertEqual(result, 1)

    def test_socks5_start_writes_owned_state(self):
        ctx = cli.ContextConfig(name="tunnel", kubeconfig=Path("./tunnel.yaml"))
        path = cli.PathConfig(
            name="bastion",
            type="ssh-socks5",
            data={"listen": "127.0.0.1:1080", "ssh_host": "jump", "ssh_user": "ops"},
        )
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            with mock.patch.object(cli, "port_is_open", return_value=False), mock.patch.object(
                cli.shutil, "which", return_value="/usr/bin/autossh"
            ), mock.patch.object(
                cli,
                "run_command",
                return_value=cli.subprocess.CompletedProcess(["autossh"], 0, "", ""),
            ):
                result = cli.ensure_socks5(ctx, path, state_dir, dry_run=False)

            state = cli.read_state(state_dir, "tunnel-bastion", "tunnels")

        self.assertEqual(result, 0)
        self.assertTrue(state["owned"])
        self.assertEqual(state["target"], "ops@jump")

    def test_vpn_status_active_does_not_run_up(self):
        ctx = cli.ContextConfig(name="corp", kubeconfig=Path("./corp.yaml"))
        path = cli.PathConfig(
            name="vpn",
            type="vpn",
            data={"backend": "command", "status": "true", "up": "false"},
        )
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
            cli, "command_status", return_value=True
        ), mock.patch.object(cli, "run_command") as run_command:
            result = cli.ensure_vpn(ctx, path, Path(tmp), dry_run=False)

        self.assertEqual(result, 0)
        run_command.assert_not_called()

    def test_manual_status_failure_returns_one(self):
        ctx = cli.ContextConfig(name="lab", kubeconfig=Path("./lab.yaml"))
        path = cli.PathConfig(
            name="manual",
            type="manual",
            data={"status": "false", "instructions": "connect first"},
        )
        with mock.patch.object(cli, "command_status", return_value=False), redirect_stderr(
            StringIO()
        ):
            result = cli.ensure_manual(ctx, path, Path("/tmp/kxup-test-state"), dry_run=False)

        self.assertEqual(result, 1)


if __name__ == "__main__":
    unittest.main()
