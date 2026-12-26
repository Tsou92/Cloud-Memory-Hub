import contextlib
import importlib.util
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

FILE = Path(__file__).resolve().parents[1] / "scripts/install_hub.py"
SPEC = importlib.util.spec_from_file_location("cmh_install_hub", FILE)
install = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(install)
ORIGIN = "https://hub.example.invalid"


class FirstInstallTests(unittest.TestCase):
    def setUp(self):
        self.connector = install.load_connector()
        self.args = SimpleNamespace(
            local=False,
            nas="nas-alias",
            ssh_port=None,
            tag="v0.1.4",
            install_dir="Cloud Hub",
            compose_project="cloud-memory-hub",
            port=8800,
            serve_port=443,
            origin=ORIGIN,
            tailscale_container="",
            agent="codex",
            network="direct",
            home=None,
            assets_dir=None,
            project="Synthetic project; echo unreachable",
            device="Synthetic device",
        )
        pairing_id = uuid4()
        invitation = "i" * 43
        self.pairing = {
            "link": f"{ORIGIN}/hub/connect#pairing_id={pairing_id}&secret={invitation}",
            "project_id": str(uuid4()),
        }

    def test_existing_ssh_alias_uses_its_config_and_pairing_arguments_are_quoted(self):
        with patch.object(
            install, "remote_script", return_value=json.dumps(self.pairing).encode()
        ) as remote:
            result = install.issue_pairing(
                self.args,
                "/volume/Cloud Hub",
                "sudo",
                self.args.project,
                self.args.device,
                self.connector,
                ORIGIN,
            )
        self.assertEqual(result, self.pairing)
        command = remote.call_args.args[1]
        self.assertEqual(shlex.split(command)[1], "/volume/Cloud Hub")
        self.assertEqual(shlex.split(command)[-2:], [self.args.project, self.args.device])
        self.assertNotIn("-p", install.ssh_command(self.args, command))
        self.assertNotIn(self.pairing["link"], command)
        self.assertTrue(remote.call_args.kwargs["private"])

    def test_rejects_wrong_pairing_origin_and_ssh_option_injection(self):
        with self.assertRaisesRegex(install.InstallError, "nas_pairing_result_invalid"):
            install.validate_pairing(
                json.dumps(self.pairing).encode(), self.connector, "https://wrong.invalid"
            )
        self.args.nas = "-oProxyCommand=some-command"
        with self.assertRaisesRegex(install.InstallError, "ssh_target_invalid"):
            install.check_arguments(self.args, self.connector)

    def test_nas_only_deploys_and_reports_the_admin_page_without_pairing(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(install.os, "umask"),
            patch.object(install, "load_connector", return_value=self.connector),
            patch.object(install, "deploy", return_value=(ORIGIN, "/safe", "docker")) as deploy,
            patch.object(install, "offer_admin_setup", create=True) as setup,
            patch.object(install, "install_client") as client,
            patch.object(self.connector, "paths_for") as paths,
            patch.object(self.connector, "automation_workspace") as workspace,
            patch.object(self.connector, "ensure_dir") as directory,
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            home = Path(tmp).resolve()
            with patch.object(Path, "home", return_value=home):
                self.assertEqual(install.main(["--nas", "nas-alias", "--nas-only"]), 0)
            self.assertEqual(list(home.iterdir()), [])
        deploy.assert_called_once()
        args, connector = deploy.call_args.args
        self.assertEqual(args.nas, "nas-alias")
        self.assertIsNone(args.agent)
        self.assertIs(connector, self.connector)
        setup.assert_called_once_with(args, self.connector, ORIGIN)
        client.assert_not_called()
        paths.assert_not_called()
        workspace.assert_not_called()
        directory.assert_not_called()
        self.assertIn(ORIGIN + "/hub", output.getvalue())
        # Later reset, backup and upgrade commands all run in this directory.
        self.assertIn("/safe", output.getvalue())

    def test_ssh_placeholder_is_rejected_before_network_or_client_setup(self):
        self.args.nas = "USER@NAS"
        with self.assertRaisesRegex(install.InstallError, "^ssh_target_placeholder$"):
            install.check_arguments(self.args, self.connector)
        with (
            patch.object(install.os, "umask"),
            patch.object(install, "load_connector", return_value=self.connector),
            patch.object(install, "deploy") as deploy,
            patch.object(install, "remote_script") as remote,
            patch.object(self.connector, "paths_for") as paths,
            contextlib.redirect_stderr(io.StringIO()) as error,
        ):
            self.assertEqual(install.main(["--nas", "USER@NAS", "--nas-only"]), 1)
        deploy.assert_not_called()
        remote.assert_not_called()
        paths.assert_not_called()
        self.assertIn("SSH 别名", error.getvalue())
        self.assertIn("USER@NAS", error.getvalue())

    def test_nas_only_and_agent_are_mutually_exclusive(self):
        with (
            patch.object(install.os, "umask"),
            patch.object(install, "deploy") as deploy,
            contextlib.redirect_stderr(io.StringIO()) as error,
            self.assertRaises(SystemExit) as stopped,
        ):
            install.main(["--nas", "nas-alias", "--nas-only", "--agent", "codex"])
        self.assertEqual(stopped.exception.code, 2)
        deploy.assert_not_called()
        self.assertIn("--nas-only", error.getvalue())
        self.assertIn("--agent", error.getvalue())

    def test_resume_reuses_private_invitation_without_issuing_another_device(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            workspace = home / "Synthetic workspace"
            workspace.mkdir()
            remote = SimpleNamespace(network_status={"action_required": False})
            with (
                patch.object(self.connector, "Remote", return_value=remote),
                patch.object(install, "issue_pairing", return_value=self.pairing) as pairing,
                patch.object(
                    self.connector, "connect", return_value={"status": "configured"}
                ) as connect,
            ):
                for _ in range(2):
                    install.install_client(
                        self.args, self.connector, home, workspace, ORIGIN, "/safe", "docker"
                    )
                pairing.assert_called_once()
                self.assertEqual(connect.call_count, 2)
                self.assertEqual(connect.call_args.args[0], self.pairing["link"])
            saved = next(home.glob(".cloud-memory-hub/first-install/*/pairing.json"))
            self.assertEqual(saved.stat().st_mode & 0o777, 0o600)

    def test_pending_codex_trust_is_not_an_automatic_ready_result(self):
        result = {
            "status": "configured",
            "automation": {"status": "configured", "host_review_required": True},
        }
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(install.show_client_result(result, "codex"), 3)
        self.assertIn("Review hooks", output.getvalue())

    def test_open_code_installation_points_to_the_correct_host(self):
        result = {"status": "configured", "automation": {"status": "configured"}}
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(install.show_client_result(result, "opencode"), 0)
        self.assertIn("请在这个目录重启 OpenCode", output.getvalue())

    def test_legacy_admin_opens_login_and_copies_the_secret_only_via_stdin(self):
        token = "synthetic" * 5
        finished = SimpleNamespace(returncode=0)
        with (
            patch.object(install.sys, "platform", "darwin"),
            patch.object(install, "read_admin_entry", return_value=(ORIGIN, "login", token)),
            patch.object(install.shutil, "which", return_value="/usr/bin/open"),
            patch.object(install.subprocess, "run", return_value=finished) as launch,
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            self.assertTrue(install.open_admin_entry(self.args, self.connector))
        browser, copy = launch.call_args_list
        self.assertEqual(copy.args[0], ["/usr/bin/pbcopy"])
        self.assertEqual(copy.kwargs["input"], token.encode())
        self.assertEqual(browser.args[0], ["/usr/bin/open", ORIGIN + "/hub/login"])
        self.assertNotIn(token, output.getvalue())

    def test_session_only_admin_opens_login_without_copying_anything(self):
        response = json.dumps({"origin": ORIGIN, "session_only": True}).encode()
        with (
            patch.object(install.sys, "platform", "darwin"),
            patch.object(install, "remote_script", return_value=response),
            patch.object(install.shutil, "which", return_value="/usr/bin/open"),
            patch.object(
                install.subprocess, "run", return_value=SimpleNamespace(returncode=0)
            ) as launch,
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            self.assertTrue(install.open_admin_entry(self.args, self.connector))
        self.assertEqual(launch.call_count, 1)
        self.assertEqual(launch.call_args.args[0], ["/usr/bin/open", ORIGIN + "/hub/login"])
        self.assertNotIn("剪贴板", output.getvalue())

    def test_setup_proof_is_only_opened_for_the_expected_hub(self):
        proof = "a" * 64
        response = json.dumps({"origin": ORIGIN, "proof": proof}).encode()
        with patch.object(install, "remote_script", return_value=response) as remote:
            self.assertEqual(
                install.read_admin_entry(
                    self.args, self.connector, expected_origin=ORIGIN, setup_only=True
                ),
                (ORIGIN, "setup", proof),
            )
            self.assertTrue(remote.call_args.kwargs["private"])
            self.assertIn("--setup-only", remote.call_args.args[1])
            with self.assertRaisesRegex(install.InstallError, "admin_entry_unavailable"):
                install.read_admin_entry(
                    self.args, self.connector, expected_origin="https://other.invalid"
                )

    def test_windows_opens_setup_with_system_browser(self):
        proof = "a" * 64
        with (
            patch.object(install.sys, "platform", "win32"),
            patch.object(install, "read_admin_entry", return_value=(ORIGIN, "setup", proof)),
            patch.object(install.os, "startfile", create=True) as browser,
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            self.assertTrue(
                install.open_admin_entry(
                    self.args, self.connector, expected_origin=ORIGIN, setup_only=True
                )
            )
        browser.assert_called_once_with(ORIGIN + "/hub/setup#proof=" + proof)
        self.assertNotIn(proof, output.getvalue())

    def test_local_install_bypasses_ssh_and_client_pairing(self):
        origin = "http://127.0.0.1:8890"
        with (
            patch.object(install, "load_local_installer") as installer,
            patch.object(install, "deploy") as nas,
            patch.object(install, "install_client") as client,
            patch.object(install.os, "umask"),
            patch.object(install, "offer_admin_setup") as setup,
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            installer.return_value.deploy_local.return_value = origin
            installer.return_value.directory_for.return_value = Path("/synthetic/local-server")
            self.assertEqual(install.main(["--local", "--port", "8890"]), 0)
        self.assertIn(origin + "/hub", output.getvalue())
        self.assertIn("/synthetic/local-server", output.getvalue())
        nas.assert_not_called()
        client.assert_not_called()
        self.assertEqual(setup.call_args.args[-1], origin)

    def test_local_deployment_can_pair_the_first_device(self):
        origin = "http://127.0.0.1:8800"
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch.object(install, "load_connector", return_value=self.connector),
            patch.object(install, "load_local_installer") as local,
            patch.object(install, "install_client") as pair,
            patch.object(install, "deploy") as nas,
            patch.object(install.os, "umask"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            home = Path(temporary).resolve()
            workspace = home / "Synthetic project"
            workspace.mkdir()
            local.return_value.deploy_local.return_value = origin
            local.return_value.directory_for.return_value = home / "local-install"
            pair.return_value = {"status": "configured", "automation": {"status": "configured"}}
            result = install.main(
                ["--local", "--agent", "claude", "--workspace", str(workspace), "--home", str(home)]
            )
        self.assertEqual(result, 0)
        self.assertEqual(
            pair.call_args.args[3:], (workspace, origin, str(home / "local-install"), "local")
        )
        nas.assert_not_called()

    def test_local_invitation_uses_the_verified_container_pipe(self):
        self.args.local = True
        origin = "http://127.0.0.1:8800"
        self.pairing["link"] = self.pairing["link"].replace(ORIGIN, origin)
        with (
            patch.object(install, "load_local_installer") as local,
            patch.object(install, "remote_script") as remote,
        ):
            entry = local.return_value.local_first_device
            entry.return_value = json.dumps(self.pairing).encode()
            result = install.issue_pairing(
                self.args, "/synthetic", "local", "Project", "Device", self.connector, origin
            )
        self.assertEqual(result, self.pairing)
        self.assertEqual(entry.call_args.kwargs["project"], "Project")
        remote.assert_not_called()

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires Bash")
    def test_nas_preflight_checks_dependencies_without_creating_installation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            binary = root / "bin"
            binary.mkdir()
            for name in ("curl", "sha256sum", "tar", "flock"):
                (binary / name).symlink_to(shutil.which("true"))
            (binary / "python3").symlink_to(Path(sys.executable).resolve())
            docker = binary / "docker"
            docker.write_text(
                '#!/bin/sh\n[ -z "${CMH_DATA_VOLUME}${CMH_CONFIG_VOLUME}'
                '${CMH_BACKUPS_VOLUME}${CMH_GOVERNANCE_VOLUME}" ]\n'
            )
            docker.chmod(0o700)
            uname = binary / "uname"
            uname.write_text('#!/bin/sh\ncase "$1" in -s) echo Linux;; -m) echo x86_64;; esac\n')
            uname.chmod(0o700)
            result = subprocess.run(
                [
                    shutil.which("bash"),
                    str(FILE.with_name("install_nas.sh")),
                    "v0.1.17",
                    str(root / "new-install"),
                    "cloud-memory-hub",
                    "8800",
                    ORIGIN,
                    "8443",
                    "",
                    "",
                    "--preflight",
                ],
                env={
                    **os.environ,
                    "PATH": str(binary) + os.pathsep + os.defpath,
                    "HOME": str(root),
                    **{
                        "CMH_" + name + "_VOLUME": "synthetic_foreign_volume"
                        for name in ("DATA", "CONFIG", "BACKUPS", "GOVERNANCE")
                    },
                },
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "CMH_NAS_PREFLIGHT\t" + ORIGIN)
            self.assertEqual(list(root.iterdir()), [binary])

    def test_local_admin_entry_requires_exact_loopback_origin(self):
        self.args.local = True
        with patch.object(install, "load_local_installer") as installer:
            entry = installer.return_value.local_admin_entry
            entry.return_value = json.dumps({"origin": ORIGIN, "proof": "a" * 64}).encode()
            with self.assertRaisesRegex(install.InstallError, "admin_entry_unavailable"):
                install.read_admin_entry(self.args, self.connector, setup_only=True)
            entry.return_value = b'{"origin":"http://127.0.0.1:8800"}'
            self.assertEqual(
                install.read_admin_entry(self.args, self.connector, setup_only=True),
                ("http://127.0.0.1:8800", "ready", ""),
            )
            self.assertTrue(entry.call_args.kwargs["setup_only"])

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires Bash")
    def test_nas_discovers_one_official_tailscale_container_and_rejects_ambiguity(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ("curl", "sha256sum", "tar", "flock", "python3"):
                (root / name).symlink_to(shutil.which("true"))
            (root / "dirname").symlink_to(shutil.which("dirname"))
            commands = {
                "uname": 'case "$1" in -s) echo Linux;; -m) echo x86_64;; esac',
                "docker": 'case "$3" in ps) printf "%s\\n" "$CMH_CONTAINERS";; esac',
            }
            for name, command in commands.items():
                path = root / name
                path.write_text("#!/bin/sh\n" + command + "\n")
                path.chmod(0o700)
            for containers, message in (
                (
                    "test ghcr.io/tailscale/tailscale:v1\nother unrelated:test",
                    "已找到 NAS 上的 Tailscale 容器",
                ),
                (
                    "first tailscale/tailscale\nsecond docker.io/tailscale/tailscale:v1",
                    "发现多个 Tailscale 容器",
                ),
            ):
                with self.subTest(containers=containers):
                    result = subprocess.run(
                        [
                            shutil.which("bash"),
                            str(FILE.with_name("install_nas.sh")),
                            "v0.1.8",
                            str(root / "absent/installation"),
                            "cloud-memory-hub",
                            "8800",
                            "AUTO",
                        ],
                        env={**os.environ, "PATH": str(root), "CMH_CONTAINERS": containers},
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertIn(message, result.stderr)
                    self.assertEqual(result.returncode, 1)
                    self.assertFalse((root / "absent").exists())


if __name__ == "__main__":
    unittest.main()
