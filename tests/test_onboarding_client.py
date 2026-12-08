"""Standalone installer contract: standard library only, no Hub/Core dependency."""

import contextlib
import copy
import importlib.util
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
import uuid
from codecs import BOM_UTF8
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "apps/hub/src/cloud_memory_hub/onboarding/connect.py"
SPEC = importlib.util.spec_from_file_location("cmh_standalone_connect", SCRIPT)
client = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(client)

ORIGIN = "https://hub.example.invalid"
PAIRING_ID = str(uuid.uuid4())
INVITATION = "i" * 43
LINK = f"{ORIGIN}/hub/connect#pairing_id={PAIRING_ID}&secret={INVITATION}"
BUNDLE = {
    "schema_version": 1,
    "kind": "cloud-memory-hub-pairing",
    "origin": ORIGIN,
    "instance_id": str(uuid.uuid4()),
    "device_id": str(uuid.uuid4()),
    "scope_id": str(uuid.uuid4()),
    "source_id": str(uuid.uuid4()),
}


class FakeRemote:
    """Protocol-shaped synthetic remote, never a host/model integration claim."""

    def __init__(self):
        self.calls = []
        self.claim_secrets = []
        self.lose_claim = False
        self.failure = None
        self.transform = lambda stage, value: value
        self.pending_check = lambda: None

    def __call__(self, origin):
        assert origin == ORIGIN
        return self

    def request(self, path, *, payload=None, token=None, notification=False):
        self.calls.append((path, copy.deepcopy(payload)))
        if self.failure:
            raise client.ConnectError(self.failure)
        if path.endswith("/claim"):
            self.pending_check()
            self.claim_secrets.append(payload["claimant_secret"])
            if self.lose_claim:
                self.lose_claim = False
                raise client.ConnectError("network_unavailable")
            return self.transform("claim", copy.deepcopy(BUNDLE))
        assert token == "cmhdev_v1_" + BUNDLE["device_id"] + "_" + self.claim_secrets[0]
        if path.endswith("/session"):
            value = {
                "protocol_version": 1,
                "instance_id": BUNDLE["instance_id"],
                "features": ["device_identity", "event_upload", "source_preflight"],
                "device": {
                    "device_id": BUNDLE["device_id"],
                    "status": "active",
                    "grants": [
                        {
                            "scope_id": BUNDLE["scope_id"],
                            "permissions": ["events:write", "memory:read", "history:read"],
                        }
                    ],
                },
            }
            return self.transform("session", value)
        if path.endswith("/access"):
            value = {
                key: BUNDLE[key] for key in ("instance_id", "device_id", "scope_id", "source_id")
            }
            value.update(protocol_version=1, allowed=True)
            return self.transform("source", value)
        if notification:
            return None
        method = payload["method"]
        if method == "initialize":
            result = {
                "protocolVersion": "2025-11-25",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "synthetic", "version": "1"},
            }
        elif method == "tools/list":
            result = {"tools": [{"name": name} for name in client.TOOL_NAMES]}
        elif method == "tools/call":
            assert payload["params"] == {"name": "memory_status", "arguments": {}}
            status = {
                key: BUNDLE[key] for key in ("instance_id", "device_id", "scope_id", "source_id")
            }
            status.update(
                status="connected", transport="streamable_http", client_offline_queue=False
            )
            result = {"isError": False, "structuredContent": self.transform("status", status)}
        else:
            raise AssertionError(method)
        return self.transform(method, {"jsonrpc": "2.0", "id": payload["id"], "result": result})


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        # Resolve the platform's temp-root alias before asserting no links below it.
        self.home = Path(self.temp.name).resolve() / "home with spaces"
        self.home.mkdir(mode=0o700)
        self.remote = FakeRemote()

    def connect(self, agent="claude"):
        return client.connect(LINK, agent, home=self.home, remote_factory=self.remote)

    def pending(self):
        paths = list((self.home / ".cloud-memory-hub/remote").glob("*/pending.json"))
        self.assertEqual(len(paths), 1)
        return paths[0], json.loads(paths[0].read_text(encoding="utf-8"))

    def claude_path(self):
        return self.home / ".claude/.claude.json"

    @unittest.skipUnless(os.name == "nt", "Windows DACL requires a real Windows filesystem")
    def test_windows_acl_empty_directory_and_file_roundtrip(self):
        directory = self.home / "synthetic 权限 directory"
        directory.mkdir()
        target = directory / "synthetic-empty.txt"
        target.touch()
        with patch.object(client.subprocess, "run", side_effect=AssertionError("unexpected shell")):
            with self.assertRaisesRegex(client.ConnectError, "private_acl_unavailable"):
                client.windows_acl(directory)
            client.windows_acl(target, require_private=False)
            for path in (directory, target):
                client.windows_acl(path, apply=True)
                client.windows_acl(path)
                client.windows_acl(path, apply=True)
            for data in (b"synthetic first write", b"synthetic replacement"):
                client.atomic_write(target, data)
                self.assertEqual(client.read_file(target, private=True), data)

    @unittest.skipUnless(os.name == "nt", "Windows DACL requires a real Windows filesystem")
    def test_windows_bootstrap_runtime_owner_and_interrupted_retry(self):
        native_probe = self.home / "native_probe.py"
        native_probe.write_text(
            "import runpy,sys\n"
            'read_link_stdin = runpy.run_path(sys.argv[2])["read_link_stdin"]\n'
            'assert read_link_stdin() == "synthetic-invitation"\n'
            'print("Native runtime preparation", file=sys.stderr)\n'
            'print("NATIVE_CONNECTOR_REACHED")\n'
            "raise SystemExit(int(sys.argv[1]))\n",
            encoding="ascii",
        )
        probe = self.home / "runtime.ps1"
        probe.write_text(
            r"""param(
    [string]$installer, [string]$fixture, [string]$python, [string]$nativeProbe, [string]$connector
)
$ErrorActionPreference = 'Stop'
$ast = [Management.Automation.Language.Parser]::ParseFile($installer, [ref]$null, [ref]$null)
$definitions = @(
    'Get-CmhOsArchitecture', 'Get-CmhPrivatePythonDirectory', 'Invoke-CmhConnector'
)
foreach ($name in $definitions) {
    $definition = $ast.Find({param($node)
        $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name
    }, $false)
    . ([ScriptBlock]::Create($definition.Extent.Text))
}
$baseArchitecture = $env:PROCESSOR_ARCHITECTURE
$nativeArchitecture = $env:PROCESSOR_ARCHITEW6432
try {
    $env:PROCESSOR_ARCHITEW6432 = $null
    $env:PROCESSOR_ARCHITECTURE = 'AMD64'
    if ((Get-CmhOsArchitecture) -ne 'X64') { throw 'wrong_desktop_architecture' }
    $env:PROCESSOR_ARCHITECTURE = 'x86'
    $env:PROCESSOR_ARCHITEW6432 = 'ARM64'
    if ((Get-CmhOsArchitecture) -ne 'Arm64') { throw 'wrong_native_architecture' }
} finally {
    $env:PROCESSOR_ARCHITECTURE = $baseArchitecture
    $env:PROCESSOR_ARCHITEW6432 = $nativeArchitecture
}
$entryEncoding = $OutputEncoding
try {
    $OutputEncoding = [Text.UTF8Encoding]::new($true)
    foreach ($expected in @(0, 7)) {
        $code = 99
        $nativeArgs = @('-I', $nativeProbe, "$expected", $connector)
        $output = @(Invoke-CmhConnector $python $nativeArgs 'synthetic-invitation' ([ref]$code))
        if ($code -ne $expected) {
            throw "native_exit_not_preserved_expected_${expected}_received_${code}"
        }
        if ($output -notcontains 'NATIVE_CONNECTOR_REACHED') {
            throw "native_output_not_preserved_line_count_$($output.Count)"
        }
    }
} finally {
    $OutputEncoding = $entryEncoding
}
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$sid = $identity.User
$administrator = [Security.Principal.WindowsPrincipal]::new($identity)
$base = Join-Path $fixture 'clean'
$runtime = Get-CmhPrivatePythonDirectory $base
if ($runtime -ne (Join-Path $base 'CloudMemoryHub\python')) { throw 'unexpected_runtime_path' }
Import-Module -Name (Join-Path $PSHOME 'Modules/Microsoft.PowerShell.Security')
$acl = Get-Acl -LiteralPath $runtime
if (-not $acl.AreAccessRulesProtected -or
    $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $sid.Value) {
    throw 'new_runtime_not_private'
}
if ($administrator.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    $adminSid = [Security.Principal.SecurityIdentifier]::new('S-1-5-32-544')
    $acl.SetOwner($adminSid)
    Set-Acl -LiteralPath $runtime -AclObject $acl
    $marker = Join-Path $runtime 'synthetic.txt'
    Set-Content -LiteralPath $marker 'synthetic marker'
    try {
        $null = Get-CmhPrivatePythonDirectory $base
        throw 'nonempty_directory_unexpectedly_reclaimed'
    } catch { if ($_.Exception.Message -ne 'runtime_permissions_invalid') { throw } }
    if ((Get-Content -LiteralPath $marker) -ne 'synthetic marker') { throw 'nonempty_data_changed' }
    Remove-Item -LiteralPath $marker
    $null = Get-CmhPrivatePythonDirectory $base
    $acl = Get-Acl -LiteralPath $runtime
    if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $sid.Value) {
        throw 'interrupted_runtime_not_recovered'
    }
    Write-Output 'ADMIN_OWNED_DIRECTORY_RECOVERY_VERIFIED'
}
$null = Get-CmhPrivatePythonDirectory $base
$unsafe = Join-Path $fixture 'inherited'
$null = [IO.Directory]::CreateDirectory((Join-Path $unsafe 'CloudMemoryHub\python'))
try {
    $null = Get-CmhPrivatePythonDirectory $unsafe
    throw 'inherited_directory_unexpectedly_reclaimed'
} catch { if ($_.Exception.Message -ne 'runtime_permissions_invalid') { throw } }
Write-Output 'RUNTIME_OWNER_VERIFIED'
""",
            encoding="utf-8-sig",
        )
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(probe),
                str(SCRIPT.with_name("install.ps1")),
                str(self.home),
                sys.executable,
                str(native_probe),
                str(SCRIPT),
            ],
            capture_output=True,
            timeout=90,
        )
        self.assertEqual(
            result.returncode, 0, (result.stdout + result.stderr).decode(errors="replace")
        )
        self.assertIn(b"RUNTIME_OWNER_VERIFIED", result.stdout)
        client.windows_acl(self.home / "clean/CloudMemoryHub/python")

    @unittest.skipUnless(os.name == "nt", "Windows jobs require the Win32 process API")
    def test_windows_release_timeout_stops_dependency_process_before_retry(self):
        installer = self.home / "install.py"
        target = self.home / "synthetic-install-state.txt"
        dependency = r"""
import sys
import time
from pathlib import Path

marker = Path(sys.argv[1])
while True:
    with marker.open("ab") as out:
        out.write(b"running\n")
    time.sleep(0.05)
"""
        installer.write_text(
            "import subprocess, sys\n"
            f"subprocess.run([sys.executable, '-I', '-c', {dependency!r}, sys.argv[-1]], "
            "check=True)\n",
            encoding="utf-8",
        )
        options = {"env": os.environ.copy(), "cwd": self.home}
        with patch.object(client, "WINDOWS_CLIENT_INSTALL_TIMEOUT", 10):
            with self.assertRaises(client.subprocess.TimeoutExpired):
                client._run_windows_release_installer(sys.executable, installer, target, **options)
        interrupted = target.read_bytes()
        self.assertIn(b"running\n", interrupted)
        time.sleep(0.3)
        self.assertEqual(target.read_bytes(), interrupted)

        installer.write_text(
            "import sys\nfrom pathlib import Path\nPath(sys.argv[-1]).write_bytes(b'completed')\n",
            encoding="utf-8",
        )
        self.assertEqual(
            client._run_windows_release_installer(sys.executable, installer, target, **options), 0
        )
        self.assertEqual(target.read_bytes(), b"completed")

    def test_stdlib_import_and_skill_template(self):
        expected = (ROOT / "packages/agent-skill/cloud-memory-hub-remote/SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertEqual(client.REMOTE_SKILL, expected)
        self.assertNotIn("cloud_memory_hub.", SCRIPT.read_text(encoding="utf-8"))

    def test_claim_persisted_before_network_and_private(self):
        def check():
            path, state = self.pending()
            self.assertRegex(state["claimant_secret"], client.SECRET)
            self.assertNotIn(INVITATION, path.read_text(encoding="utf-8"))
            client.check_private(path)

        self.remote.pending_check = check
        result = self.connect()
        self.assertTrue(result["remote_verified"])
        self.assertTrue(result["host_reload_required"])
        client.check_private(self.claude_path())
        self.assertTrue(
            any(p.name == "SKILL.md" for p in (self.home / ".claude/skills").rglob("*"))
        )

    def test_pending_disk_failure_happens_before_claim(self):
        with patch.object(client, "atomic_write", side_effect=OSError("synthetic disk full")):
            with self.assertRaises(OSError):
                self.connect()
        self.assertEqual(self.remote.calls, [])
        self.assertFalse(self.claude_path().exists())

    def test_automation_reuses_pairing_and_selected_network_without_token_in_arguments(self):
        project = self.home / "project with spaces"
        project.mkdir()
        executable = self.home / "stable runtime/cloud-memory-setup"
        self.remote.network_status = {"selected": "environment", "action_required": False}
        handed_off = []
        real_run = client.subprocess.run

        def run(command, **options):
            if command[0] != str(executable):
                return real_run(command, **options)
            if command[-1] == "--help":
                self.assertNotIn("input", options)
                return client.subprocess.CompletedProcess(command, 0, stdout=b"")
            self.assertEqual(
                command,
                [str(executable), "automation", "--agent", "codex", "--workspace", str(project)],
            )
            self.assertEqual(options["cwd"], project)
            pairing = json.loads(options["input"])
            self.assertEqual({key: pairing[key] for key in BUNDLE}, BUNDLE)
            self.assertEqual(pairing["network_mode"], "environment")
            self.assertNotIn(pairing["credential"], " ".join(command))
            handed_off.append(pairing)
            return client.subprocess.CompletedProcess(
                command, 0, stdout=b'{"status":"configured","background_delivery":"running"}'
            )

        with (
            patch.object(client, "installed_automation_setup", return_value=executable),
            patch.object(client.subprocess, "run", side_effect=run),
        ):
            for _ in range(2):
                result = client.connect(
                    LINK, "codex", home=self.home, remote_factory=self.remote, workspace=project
                )
                self.assertEqual(
                    result["automation"],
                    {
                        "status": "configured",
                        "background_delivery": "running",
                        "host_review_required": True,
                        "host_verified": False,
                        "workspace": str(project),
                    },
                )
        self.assertEqual(len(self.remote.claim_secrets), 1)
        self.assertEqual(handed_off, [handed_off[0]] * 2)

    def test_legacy_connection_without_explicit_workspace_never_installs_capture(self):
        with patch.object(client, "installed_automation_setup") as runtime:
            result = client.connect(LINK, "claude", home=self.home, remote_factory=self.remote)
        runtime.assert_not_called()
        self.assertEqual(result["automation"]["status"], "automation_workspace_required")

    def test_device_invite_configures_user_hooks_without_making_a_workspace(self):
        self.remote.transform = lambda stage, value: (
            {**value, "automation_mode": "device"} if stage == "claim" else value
        )
        executable = self.home / "stable-setup"

        def setup(command, **options):
            if command[-1] == "--help":
                return client.subprocess.CompletedProcess(command, 0, stdout=b"")
            self.assertEqual(command[1:], ["automation", "--agent", "claude", "--device"])
            self.assertEqual(options["cwd"], self.home)
            self.assertEqual(json.loads(options["input"])["automation_mode"], "device")
            return client.subprocess.CompletedProcess(
                command,
                0,
                stdout=b'{"status":"configured","background_delivery":"waiting","mode":"device"}',
            )

        with (
            patch.object(client, "installed_automation_setup", return_value=executable),
            patch.object(client.subprocess, "run", side_effect=setup),
        ):
            result = client.connect(
                LINK + "&mode=device", "claude", home=self.home, remote_factory=self.remote
            )
        self.assertEqual(result["automation"]["mode"], "device")
        self.assertNotIn("workspace", result["automation"])
        self.assertFalse((self.home / "Cloud Memory Hub Projects").exists())

    def test_detected_hosts_share_one_invitation_and_require_device_authorization(self):
        with (
            patch.object(client, "detect_device_agents", return_value=["claude", "codex"]),
            patch.object(
                client,
                "connect",
                return_value={"automation": {"status": "configured", "mode": "device"}},
            ) as connect,
            patch("builtins.print") as printed,
        ):
            result = client.connect_installed(LINK, home=self.home, report_json=True)
        self.assertEqual(result, 0)
        self.assertEqual(
            [call.args for call in connect.call_args_list], [(LINK, "claude"), (LINK, "codex")]
        )
        self.assertTrue(all(call.kwargs["require_device"] for call in connect.call_args_list))
        self.assertNotIn(LINK, printed.call_args.args[0])

    def test_detects_registered_codex_desktop_before_the_first_agent_config(self):
        local = self.home / "AppData/Local"
        packages = local / "Packages"
        (packages / "OpenAI.Codex_synthetic").mkdir(parents=True)
        env = {"LOCALAPPDATA": str(local)}
        with (
            patch.object(client.sys, "platform", "win32"),
            patch.object(client.shutil, "which", return_value=None),
        ):
            self.assertEqual(client.detect_device_agents(self.home, env), ["codex"])
        self.assertFalse((self.home / ".codex").exists())

    def test_detects_antigravity_and_dsh_on_windows_without_path(self):
        local = self.home / "AppData/Local"
        agy = local / "agy/bin/agy.exe"
        desktop = local / "Programs/DeepSeek Harness"
        for path in (
            agy,
            desktop / "DeepSeek Harness.exe",
            desktop / "resources/app.asar",
            desktop / "resources/runtime/cli/bin/dsh.cmd",
        ):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        with (
            patch.object(client.sys, "platform", "win32"),
            patch.object(client.shutil, "which", return_value=None),
        ):
            self.assertEqual(
                client.detect_device_agents(self.home, {"LOCALAPPDATA": str(local)}),
                ["antigravity", "dsh"],
            )

    def test_dsh_profile_registration_reuses_claim_and_reports_incomplete_host(self):
        self.remote.transform = lambda stage, value: (
            {**value, "automation_mode": "device"} if stage == "claim" else value
        )
        executable = self.home / "stable-setup"
        completed = False
        credentials = []

        def setup(command, **options):
            if command[-1] == "--help":
                return client.subprocess.CompletedProcess(command, 0, stdout=b"")
            self.assertEqual(
                command[1:], ["automation", "--agent", "dsh", "--device", "--register-host"]
            )
            pairing = json.loads(options["input"])
            credentials.append(pairing["credential"])
            response = (
                b'{"status":"configured","background_delivery":"waiting","mode":"device"}'
                if completed
                else b'{"status":"dsh_profile_action_required"}'
            )
            return client.subprocess.CompletedProcess(
                command, 0 if completed else 3, stdout=response
            )

        with (
            patch.object(client, "installed_automation_setup", return_value=executable),
            patch.object(client.subprocess, "run", side_effect=setup),
        ):
            first = client.connect(
                LINK + "&mode=device", "dsh", home=self.home, remote_factory=self.remote
            )
            with patch("builtins.print") as printed:
                client.write_connection_status("dsh", first)
            status = json.loads(printed.call_args.args[0])
            self.assertEqual(status["mcp"], "not_configured")
            self.assertEqual(status["error"], "dsh_profile_action_required")
            completed = True
            second = client.connect(
                LINK + "&mode=device", "dsh", home=self.home, remote_factory=self.remote
            )
        self.assertEqual(second["automation"]["status"], "configured")
        self.assertEqual(len(self.remote.claim_secrets), 1)
        self.assertEqual(credentials, [credentials[0]] * 2)

    def test_opencode_automation_requires_a_supported_host_version(self):
        args = ("opencode", self.home, {}, BUNDLE, "synthetic-token", None, {})
        with (
            patch.object(client, "automation_release_version", return_value="0.1.21"),
            patch.object(client.shutil, "which", return_value="/fixture/opencode"),
        ):
            for version in (b"1.18.29", b"opencode v2.1.9"):
                with (
                    self.subTest(version=version),
                    patch.object(client, "run_host", return_value=version),
                ):
                    reply = client.configure_automation(*args)
                    self.assertEqual(reply["status"], "unsupported_agent")
            with patch.object(client, "run_host", return_value=b"opencode v2.2.6"):
                reply = client.configure_automation(*args)
                self.assertEqual(reply["status"], "automation_workspace_required")

    def test_opencode_automation_skips_the_host_probe_without_a_supported_runtime(self):
        with (
            patch.object(client, "automation_release_version", return_value=None),
            patch.object(client.shutil, "which") as locate_host,
        ):
            reply = client.configure_automation(
                "opencode", self.home, {}, BUNDLE, "synthetic-token", None, {}
            )
        locate_host.assert_not_called()
        self.assertEqual(reply["status"], "unsupported_agent")

    def test_windows_automation_probe_allows_cold_client_start(self):
        setup = self.home / "cloud-memory-setup.exe"
        reply = client.subprocess.CompletedProcess(
            [],
            0,
            stdout=b'{"status":"configured","mode":"device","background_delivery":"waiting"}',
        )
        with (
            patch.object(client.sys, "platform", "win32"),
            patch.object(client, "installed_automation_setup", return_value=setup),
            patch.object(client.subprocess, "run", return_value=reply) as launch,
        ):
            result = client.configure_automation(
                "codex", self.home, {}, {**BUNDLE, "automation_mode": "device"}, "fixture", None, {}
            )
        self.assertEqual(result["status"], "configured")
        self.assertEqual(launch.call_args_list[0].args[0], [str(setup), "automation", "--help"])
        self.assertEqual(launch.call_args_list[0].kwargs["timeout"], 30)
        self.assertEqual(launch.call_args_list[1].kwargs["timeout"], 180)

    def test_home_cannot_become_an_automation_workspace(self):
        with patch.object(client, "installed_automation_setup") as runtime:
            result = client.connect(
                LINK, "claude", home=self.home, remote_factory=self.remote, workspace=self.home
            )
        runtime.assert_not_called()
        self.assertEqual(result["automation"], {"status": "automation_workspace_required"})

    @unittest.skipIf(os.name == "nt", "Native project automation uses POSIX ownership")
    def test_managed_pairing_from_home_installs_hooks_only_for_the_verified_source(self):
        executable = self.home / "stable runtime/cloud-memory-setup"
        projects = self.home / "Cloud Memory Hub Projects"
        runs = []

        def run(command, **options):
            if command[-1] == "--help":
                return client.subprocess.CompletedProcess(command, 0, stdout=b"")
            workspace = options["cwd"]
            self.assertEqual(command[-2:], ["--workspace", str(workspace)])
            self.assertEqual(workspace.parent, projects)
            self.assertEqual(workspace.stat().st_mode & 0o777, 0o700)
            source = json.loads(options["input"])
            self.assertEqual(source["scope_id"], BUNDLE["scope_id"])
            self.assertEqual(source["source_id"], BUNDLE["source_id"])
            runs.append(workspace)
            return client.subprocess.CompletedProcess(
                command, 0, stdout=b'{"status":"configured","background_delivery":"running"}'
            )

        with (
            contextlib.chdir(self.home),
            patch.object(client, "installed_automation_setup", return_value=executable),
            patch.object(client.subprocess, "run", side_effect=run),
        ):
            original = client.connect(LINK, "codex", home=self.home, remote_factory=self.remote)
            self.assertEqual(original["automation"]["status"], "automation_workspace_required")
            self.assertFalse(projects.exists())
            for _ in range(2):
                result = client.connect(
                    LINK,
                    "codex",
                    home=self.home,
                    remote_factory=self.remote,
                    managed_workspace=True,
                )
                self.assertEqual(result["automation"]["workspace"], str(runs[-1]))
                self.assertTrue(result["automation"]["host_review_required"])
            for scope in (BUNDLE["scope_id"], str(uuid.uuid4())):
                other_link = LINK.replace(PAIRING_ID, str(uuid.uuid4()))
                with patch.dict(
                    BUNDLE,
                    scope_id=scope,
                    source_id=str(uuid.uuid4()),
                    device_id=str(uuid.uuid4()),
                ):
                    result = client.connect(
                        other_link,
                        "codex",
                        home=self.home,
                        remote_factory=FakeRemote(),
                        managed_workspace=True,
                    )
                    self.assertEqual(result["automation"]["workspace"], str(runs[-1]))
        self.assertEqual(len(self.remote.claim_secrets), 1)
        self.assertEqual(runs[0], runs[1])
        self.assertEqual(len(set(runs)), 3)
        self.assertFalse((self.home / ".codex/hooks.json").exists())

    @unittest.skipIf(os.name == "nt", "Native project automation uses POSIX ownership")
    def test_managed_workspace_rejects_a_planted_directory_symlink(self):
        outside = self.home / "unrelated"
        outside.mkdir()
        (self.home / "Cloud Memory Hub Projects").symlink_to(outside, target_is_directory=True)
        with (
            patch.object(client, "installed_automation_setup", return_value=Path("/test")),
            patch.object(client.subprocess, "run") as hook,
        ):
            result = client.connect(
                LINK, "codex", home=self.home, remote_factory=self.remote, managed_workspace=True
            )
        self.assertEqual(result["automation"], {"status": "unsafe_path"})
        hook.assert_not_called()
        self.assertEqual(list(outside.iterdir()), [])

    def test_managed_pairing_cli_reports_when_capture_was_not_installed(self):
        result = {
            "status": "configured",
            "agent": "codex",
            "server": "synthetic",
            "automation": {"status": "automation_runtime_unavailable"},
        }
        output = io.StringIO()
        with (
            patch.object(client, "connect", return_value=result) as connect,
            contextlib.redirect_stdout(output),
        ):
            self.assertEqual(
                client.main(["--link", LINK, "--agent", "codex", "--managed-workspace"]), 3
            )
        self.assertTrue(connect.call_args.kwargs["managed_workspace"])
        self.assertIsNone(connect.call_args.kwargs["workspace"])
        self.assertIn("自动采集尚未配置", output.getvalue())

    @unittest.skipIf(os.name == "nt", "Mac release discovery uses POSIX ownership")
    def test_automation_prepares_only_the_verified_matching_release(self):
        tag, version = "v1.2.3", "1.2.3"
        prefix = f"cloud-memory-hub-client-{tag}-macos-arm64"
        filename = prefix + ".tar.gz"
        local_archive = self.home / filename
        installer = b"raise SystemExit(0)\n"
        manifest = {
            "kind": "cloud-memory-hub-mac-client",
            "release": version,
            "architecture": "arm64",
            "files": {"install.py": client.digest(installer)},
        }
        with tarfile.open(local_archive, "w:gz") as archive:
            for name, content in (
                ("manifest.json", client.json_bytes(manifest)),
                ("install.py", installer),
            ):
                info = tarfile.TarInfo(f"{prefix}/{name}")
                info.size = len(content)
                archive.addfile(info, io.BytesIO(content))
        data = local_archive.read_bytes()
        checksum = client.digest(data)
        target = self.home / client.CLIENT_RELEASE_ROOT / f"{version}-arm64"
        command = target / "venv/bin/cloud-memory-setup"
        fetched = []

        def download(_opener, url, destination, _limit):
            fetched.append(url)
            base = f"{client.CLIENT_RELEASE_ORIGIN}/{tag}/"
            if url == base + "SHA256SUMS":
                destination.write_text(f"{expected}  {filename}\n")
            else:
                self.assertEqual(url, base + filename)
                destination.write_bytes(data)
            return checksum

        python = self.home / "stable python/python3.12"
        interrupted = False

        def run(args, **options):
            nonlocal interrupted
            self.assertEqual(args[:2], [str(python), "-I"])
            self.assertEqual(args[3:], ["--target", str(target)])
            self.assertEqual(Path(args[2]).read_bytes(), installer)
            self.assertEqual(options["cwd"].name, prefix)
            self.assertEqual(options["stdin"], client.subprocess.DEVNULL)
            if not interrupted:
                interrupted = True
                target.mkdir(mode=0o700)
                (target / "partial.txt").write_text("synthetic incomplete release")
                raise client.subprocess.TimeoutExpired(args, 300)
            command.parent.mkdir(parents=True, mode=0o700)
            command.write_text("#!/bin/sh\nexit 0\n")
            command.chmod(0o700)
            marker = target / "installation.json"
            marker.write_bytes(
                client.json_bytes(
                    {
                        "schema_version": 1,
                        "release": version,
                        "architecture": "arm64",
                        "distribution_sha256": client.digest(client.json_bytes(manifest)),
                    }
                )
            )
            marker.chmod(0o600)
            return client.subprocess.CompletedProcess(args, 0)

        with (
            patch.object(client, "CLIENT_RELEASE_TAG", tag),
            patch.object(client.sys, "platform", "darwin"),
            patch.object(client.platform, "machine", return_value="arm64"),
            patch.object(client, "stable_automation_python", return_value=python),
            patch.object(client, "download_client_asset", side_effect=download),
            patch.object(client.subprocess, "run", side_effect=run) as install,
        ):
            expected = "0" * 64
            with self.assertRaisesRegex(
                client.ConnectError, "automation_release_checksum_mismatch"
            ):
                client.prepare_automation_setup(self.home, {})
            install.assert_not_called()
            self.assertFalse(target.exists())
            expected = checksum
            target.mkdir(mode=0o700)
            external = target / "unowned.txt"
            external.write_text("synthetic pre-existing files")
            self.assertIsNone(client.prepare_automation_setup(self.home, {}))
            self.assertEqual(external.read_text(), "synthetic pre-existing files")
            target.rename(target.with_name("observed-existing-directory"))
            with self.assertRaises(client.subprocess.TimeoutExpired):
                client.prepare_automation_setup(self.home, {})
            self.assertIsNone(client.installed_automation_setup(self.home))
            self.assertEqual(client.prepare_automation_setup(self.home, {}), command)
            self.assertEqual(client.installed_automation_setup(self.home), command)
            snapshots = list(target.parent.glob(f".{target.name}.interrupted-*/partial.txt"))
            self.assertEqual(len(snapshots), 1)
            self.assertEqual(snapshots[0].read_text(), "synthetic incomplete release")
            self.assertFalse((target.parent / f".{target.name}.installing.json").exists())
            self.assertEqual(len(fetched), 6)
            self.assertEqual(install.call_count, 2)

    def test_automation_archive_rejects_paths_and_links(self):
        prefix = "synthetic-client"
        for name, kind in (
            (f"{prefix}/../outside", tarfile.REGTYPE),
            (f"{prefix}/link", tarfile.SYMTYPE),
        ):
            with self.subTest(name=name):
                archive_path = self.home / "client.tar.gz"
                with tarfile.open(archive_path, "w:gz") as archive:
                    info = tarfile.TarInfo(name)
                    info.type = kind
                    info.linkname = "../outside"
                    archive.addfile(info)
                with self.assertRaisesRegex(
                    client.ConnectError, "automation_release_archive_unsafe"
                ):
                    client.unpack_client_release(archive_path, self.home, prefix)
                self.assertFalse((self.home / "outside").exists())

    def test_automation_archive_bounds_decompression_before_extraction(self):
        archive_path = self.home / "client.tar.gz"
        with tarfile.open(archive_path, "w:gz") as archive:
            content = b"x" * 1024
            info = tarfile.TarInfo("synthetic-client/file")
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
        with (
            patch.object(client, "CLIENT_EXPANDED_LIMIT", 32),
            self.assertRaisesRegex(client.ConnectError, "automation_release_archive_limit"),
        ):
            client.unpack_client_release(archive_path, self.home, "synthetic-client")
        self.assertFalse((self.home / "synthetic-client").exists())

    def test_automation_release_redirects_remain_on_github_https(self):
        client.require_client_asset_url(
            "https://release-assets.githubusercontent.com/asset?sig=synthetic"
        )
        for url in (
            "http://github.com/file",
            "https://github.com.example.invalid/file",
            "https://github.com@untrusted.example.invalid/file",
            "https://github.com:444/file",
        ):
            with (
                self.subTest(url=url),
                self.assertRaisesRegex(client.ConnectError, "automation_release_redirect_rejected"),
            ):
                client.require_client_asset_url(url)

    def test_lost_claim_response_retries_same_secret(self):
        self.remote.lose_claim = True
        with self.assertRaisesRegex(client.ConnectError, "network_unavailable"):
            self.connect()
        self.assertFalse(self.claude_path().exists())
        self.connect()
        self.assertEqual(len(self.remote.claim_secrets), 2)
        self.assertEqual(*self.remote.claim_secrets)

    def test_idempotent_completed_install_no_new_claim_or_config_rewrite(self):
        self.connect()
        before = self.claude_path().stat().st_mtime_ns
        self.connect()
        self.assertEqual(before, self.claude_path().stat().st_mtime_ns)
        self.assertEqual(len(self.remote.claim_secrets), 1)

    def test_other_claude_configuration_preserved_and_backed_up(self):
        self.claude_path().parent.mkdir()
        original = b'{"mcpServers":{"other":{"command":"old"}},"custom":false}\n'
        self.claude_path().write_bytes(original)
        result = self.connect()
        actual = json.loads(self.claude_path().read_text(encoding="utf-8"))
        actual["mcpServers"].pop(result["server"])
        self.assertEqual(actual, json.loads(original))
        path, state = self.pending()
        first = state["plans"]["claude"][0]
        self.assertEqual((path.parent / first["backup"]).read_bytes(), original)
        client.check_private(path.parent / first["backup"])

    def test_codex_append_preserves_existing_toml_semantics(self):
        path = self.home / ".codex/config.toml"
        path.parent.mkdir()
        original = (
            b'# retained comment\nmodel = "synthetic"\n[mcp_servers.other]\ncommand = "other"\n'
        )
        path.write_bytes(original)
        result = self.connect("codex")
        actual = client.tomllib.loads(path.read_text(encoding="utf-8"))
        added = actual["mcp_servers"].pop(result["server"])
        self.assertTrue(added["http_headers"]["Authorization"].startswith("Bearer cmhdev_v1_"))
        self.assertEqual(actual, client.tomllib.loads(original.decode()))
        self.assertTrue(path.read_bytes().startswith(original))

    def test_generic_is_private_and_does_not_touch_agent_paths(self):
        result = self.connect("generic")
        path = Path(result["private_state"]) / "mcp.json"
        client.check_private(path)
        self.assertFalse((self.home / ".claude").exists())
        self.assertFalse((self.home / ".codex").exists())

    def test_configuration_edit_after_install_is_conflict_and_retained(self):
        self.connect()
        self.claude_path().write_text('{"changed":"by user"}')
        with self.assertRaisesRegex(client.ConnectError, "managed_configuration_conflict"):
            self.connect()
        self.assertEqual(self.claude_path().read_text(encoding="utf-8"), '{"changed":"by user"}')

    def test_existing_same_name_not_adopted(self):
        self.claude_path().parent.mkdir()
        name = "cloud_memory_hub_" + BUNDLE["source_id"].replace("-", "")[:16]
        content = json.dumps({"mcpServers": {name: {"url": "https://other.invalid"}}})
        self.claude_path().write_text(content)
        with self.assertRaisesRegex(client.ConnectError, "managed_configuration_conflict"):
            self.connect()
        self.assertEqual(self.claude_path().read_text(encoding="utf-8"), content)

    def test_durable_plan_recovers_partial_write_without_replacing_identity(self):
        real_write = client.atomic_write

        def fail_skill(path, data):
            if path.name == "SKILL.md":
                raise OSError("synthetic disk failure")
            real_write(path, data)

        with patch.object(client, "atomic_write", side_effect=fail_skill):
            with self.assertRaises(OSError):
                self.connect()
        self.assertTrue(self.claude_path().exists())
        self.connect()
        self.assertEqual(len(self.remote.claim_secrets), 1)

    def test_config_edit_during_planning_is_not_adopted_as_baseline(self):
        self.claude_path().parent.mkdir()
        self.claude_path().write_text('{"model":"old"}')
        real_plan = client.Installation.plan

        def race(installation, agent, files):
            self.claude_path().write_text('{"model":"new"}')
            return real_plan(installation, agent, files)

        with patch.object(client.Installation, "plan", race):
            with self.assertRaisesRegex(client.ConnectError, "managed_configuration_conflict"):
                self.connect()
        self.assertEqual(
            json.loads(self.claude_path().read_text(encoding="utf-8")), {"model": "new"}
        )
        self.assertFalse((self.home / ".claude/skills").exists())
        _, state = self.pending()
        self.assertEqual(state["plans"], {})

    def test_dotenv_edit_during_planning_prevents_all_live_writes(self):
        directory = self.home / ".hermes"
        directory.mkdir()
        config = directory / "config.yaml"
        config.write_bytes(b"model: old\n")
        envfile = directory / ".env"
        envfile.write_bytes(b"SYNTHETIC=old\n")
        real_plan = client.Installation.plan

        def race(installation, agent, files):
            envfile.write_bytes(b"SYNTHETIC=new\n")
            return real_plan(installation, agent, files)

        with (
            patch.object(client, "staged_host_config", return_value=b"model: proposed\n"),
            patch.object(client.Installation, "plan", race),
        ):
            with self.assertRaisesRegex(client.ConnectError, "managed_configuration_conflict"):
                self.connect("hermes")
        self.assertEqual(envfile.read_bytes(), b"SYNTHETIC=new\n")
        self.assertEqual(config.read_bytes(), b"model: old\n")
        self.assertFalse((directory / "skills").exists())

    def test_skill_created_during_planning_is_not_overwritten(self):
        real_plan = client.Installation.plan
        created = []

        def race(installation, agent, files):
            path = next(path for path, _, _ in files if path.name == "SKILL.md")
            path.parent.mkdir(parents=True)
            path.write_text("external skill")
            created.append(path)
            return real_plan(installation, agent, files)

        with patch.object(client.Installation, "plan", race):
            with self.assertRaisesRegex(client.ConnectError, "managed_configuration_conflict"):
                self.connect()
        self.assertFalse(self.claude_path().exists())
        self.assertEqual(created[0].read_text(encoding="utf-8"), "external skill")

    def test_changed_opencode_credential_file_blocks_rerun(self):
        with patch.object(client, "staged_host_config", return_value=b"{}"):
            result = self.connect("opencode")
        header = Path(result["private_state"]) / "authorization.header"
        header.write_text("synthetic changed header")
        with self.assertRaisesRegex(client.ConnectError, "managed_configuration_conflict"):
            self.connect("opencode")
        self.assertEqual(header.read_text(encoding="utf-8"), "synthetic changed header")

    def test_pending_plan_cannot_redirect_staged_file(self):
        self.connect()
        path, state = self.pending()
        state["plans"]["claude"][0]["staged"] = "../foreign"
        path.write_text(json.dumps(state))
        with self.assertRaisesRegex(client.ConnectError, "pending_state_invalid"):
            self.connect()

    def test_mcp_text_result_is_supported_without_weakening_binding(self):
        def text_result(stage, value):
            if stage == "tools/call":
                status = value["result"].pop("structuredContent")
                value["result"]["content"] = [{"type": "text", "text": json.dumps(status)}]
            return value

        self.remote.transform = text_result
        self.connect()

    def test_errors_offer_distinct_recovery_and_generic_is_not_host_success(self):
        self.assertIn("Tailscale", client.recovery_message("network_unavailable"))
        self.assertIn("生成新连接", client.recovery_message("pairing_expired"))
        self.assertNotIn("重试原链接", client.recovery_message("pairing_expired"))
        self.assertIn("备份", client.recovery_message("managed_configuration_conflict"))
        self.assertIn("不需要 sudo", client.recovery_message("private_acl_unavailable"))
        result = {"agent": "generic", "server": "synthetic", "private_state": "/synthetic"}
        output = io.StringIO()
        with (
            patch.object(client, "connect", return_value=result),
            contextlib.redirect_stdout(output),
        ):
            self.assertEqual(client.main(["--agent", "generic", "--link", LINK]), 0)
        self.assertIn("仍需将它添加", output.getvalue())
        self.assertNotIn("已配置 generic", output.getvalue())

    def test_changed_invitation_same_id_rejected(self):
        self.connect()
        with self.assertRaisesRegex(client.ConnectError, "pending_state_invalid"):
            client.connect(
                LINK.replace(INVITATION, "z" * 43),
                "claude",
                home=self.home,
                remote_factory=self.remote,
            )

    def test_network_action_stops_before_claim_or_host_config_and_retry_preserves_identity(self):
        self.remote.network_status = {
            "requested": "auto",
            "selected": "direct",
            "hostname": "hub.example.invalid",
            "environment_available": False,
            "direct_available": True,
            "action_required": True,
            "health_verified": True,
        }
        result = self.connect()
        self.assertEqual(result["status"], "network_action_required")
        self.assertFalse(result["remote_verified"])
        self.assertFalse(result["host_connection_verified"])
        self.assertEqual(self.remote.calls, [])
        self.assertFalse(self.claude_path().exists())
        path, before = self.pending()
        self.assertNotIn("bundle", before)
        self.remote.network_status["action_required"] = False
        self.remote.network_status["environment_available"] = True
        self.remote.network_status["selected"] = "environment"
        self.assertEqual(self.connect()["status"], "configured")
        after = json.loads(path.read_text())
        self.assertEqual(before["claimant_secret"], after["claimant_secret"])
        self.assertEqual(self.remote.claim_secrets, [before["claimant_secret"]])

    def test_claimed_identity_and_pending_plan_survive_later_network_action(self):
        self.connect()
        path, before = self.pending()
        self.remote.network_status = {"action_required": True, "health_verified": True}
        calls = list(self.remote.calls)
        self.assertEqual(self.connect()["status"], "network_action_required")
        self.assertEqual(json.loads(path.read_text()), before)
        self.assertEqual(self.remote.calls, calls)

    def test_network_action_cli_never_says_connection_complete(self):
        output, errors = io.StringIO(), io.StringIO()
        pending = {"status": "network_action_required", "agent": "codex"}
        with (
            patch.object(client, "connect", return_value=pending),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            self.assertEqual(client.main(["--agent", "codex", "--link", LINK]), 2)
        self.assertNotIn("已配置", output.getvalue() + errors.getvalue())
        self.assertIn("DOMAIN,hub.example.invalid,DIRECT", errors.getvalue())
        self.assertIn("NO_PROXY", errors.getvalue())
        self.assertIn("图形客户端", errors.getvalue())
        self.assertIn("/mcp", errors.getvalue())
        self.assertIn("memory_status", errors.getvalue())
        self.assertNotIn(INVITATION, output.getvalue() + errors.getvalue())

    def test_unknown_response_fields_or_foreign_origin_rejected(self):
        for mutation in (
            {"credential": "must-not-be-returned"},
            {"origin": "https://foreign.invalid"},
            {"schema_version": True},
        ):
            with self.subTest(mutation=mutation):
                value = dict(BUNDLE, **mutation)
                with self.assertRaises(client.ConnectError):
                    client.validate_bundle(value, ORIGIN)

    def test_session_scope_source_and_mcp_binding_fail_closed(self):
        for stage, mutation in (
            ("session", {"instance_id": str(uuid.uuid4())}),
            ("source", {"allowed": False}),
            ("source", {"source_id": str(uuid.uuid4())}),
            ("status", {"device_id": str(uuid.uuid4())}),
            ("status", {"client_offline_queue": True}),
            ("tools/list", {"error": {"message": "unsafe raw text"}}),
        ):
            with self.subTest(stage=stage, mutation=mutation):
                self.remote.transform = lambda actual, value, mutation=mutation, stage=stage: (
                    dict(value, **mutation) if actual == stage else value
                )
                with self.assertRaises(client.ConnectError):
                    self.connect()
                self.assertFalse(self.claude_path().exists())

    def test_mcp_tool_catalog_rejects_unknown_partial_duplicate_and_invalid_entries(self):
        legacy = [{"name": name} for name in sorted(client.TOOL_NAMES)]
        for tools in (
            legacy[:-1],
            [*legacy, {"name": "unknown_tool"}],
            [*legacy, {"name": "session_briefs"}],
            [*legacy, legacy[0]],
            [*legacy, {"name": ["session_briefs"]}],
        ):
            with self.subTest(tools=tools):
                self.remote.transform = lambda stage, value, tools=tools: (
                    {**value, "result": {"tools": tools}} if stage == "tools/list" else value
                )
                with self.assertRaisesRegex(client.ConnectError, "mcp_tools_invalid"):
                    self.connect()
                self.assertFalse(self.claude_path().exists())

    def test_only_claim_and_read_only_mcp_status_are_called(self):
        self.connect()
        tools = [
            body["params"]["name"]
            for _, body in self.remote.calls
            if body and body.get("method") == "tools/call"
        ]
        self.assertEqual(tools, ["memory_status"])
        self.assertFalse(any(path.endswith("/events") for path, _ in self.remote.calls))

    def test_symlink_target_refused(self):
        target = self.home / "other"
        target.write_text("original")
        self.claude_path().parent.mkdir()
        try:
            self.claude_path().symlink_to(target)
        except OSError:
            self.skipTest("Host does not permit symlinks; Windows ACL tests still execute")
        with self.assertRaisesRegex(client.ConnectError, "unsafe_path"):
            self.connect()
        self.assertEqual(target.read_text(encoding="utf-8"), "original")

    @unittest.skipIf(os.name == "nt", "POSIX permission case; Windows uses ACL")
    def test_world_readable_pending_rejected(self):
        self.connect()
        path, _ = self.pending()
        path.chmod(0o644)
        with self.assertRaisesRegex(client.ConnectError, "private_permissions_required"):
            self.connect()

    def test_json_duplicate_keys_refused(self):
        with self.assertRaisesRegex(client.ConnectError, "invalid_json"):
            client.parse_json(b'{"x":1,"x":2}')

    def test_bad_link_and_nonloopback_http_rejected(self):
        for link in (
            LINK.replace("https://", "http://"),
            LINK.replace("#", "?"),
            LINK + "&secret=" + INVITATION,
            LINK.replace("/hub/connect", "/else"),
            LINK.replace("hub.example.invalid", "user@hub.example.invalid"),
        ):
            with self.subTest(link=link):
                with self.assertRaises(client.ConnectError):
                    client.parse_link(link)
        self.assertEqual(
            client.parse_link(LINK.replace(ORIGIN, "http://127.0.0.1:1234"))[0],
            "http://127.0.0.1:1234",
        )

    def test_default_environment_not_overridden(self):
        with patch.dict(
            os.environ, {"CODEX_HOME": "/synthetic/codex", "CLAUDE_CONFIG_DIR": "/synthetic/claude"}
        ):
            env = client.agent_environment()
            self.assertEqual(env["CODEX_HOME"], "/synthetic/codex")
            isolated = client.agent_environment(self.home)
            self.assertEqual(isolated["CODEX_HOME"], str(self.home / ".codex"))

    def test_jsonc_is_selected_without_parsing_or_mutating(self):
        directory = self.home / ".config/opencode"
        directory.mkdir(parents=True)
        path = directory / "opencode.jsonc"
        path.write_text('{ /* keep */ "mcp": {} }')
        selected, _ = client.paths_for("opencode", self.home, client.agent_environment(self.home))
        self.assertEqual(selected, path)
        self.assertIn("keep", path.read_text(encoding="utf-8"))

    def test_custom_opencode_override_is_explicitly_unsupported(self):
        with self.assertRaisesRegex(client.ConnectError, "opencode_custom_config_requires_review"):
            client.paths_for("opencode", self.home, {"OPENCODE_CONFIG": "/synthetic/custom.jsonc"})

    def test_hermes_profile_respects_explicit_home_without_guessing(self):
        selected = self.home / "selected-profile"
        config, _ = client.paths_for(
            "hermes", self.home, {"HERMES_PROFILE": "synthetic", "HERMES_HOME": str(selected)}
        )
        self.assertEqual(config, selected / "config.yaml")
        with self.assertRaisesRegex(client.ConnectError, "hermes_profile_requires_review"):
            client.paths_for("hermes", self.home, {"HERMES_PROFILE": "synthetic"})

    def test_redirect_refused(self):
        with self.assertRaisesRegex(client.ConnectError, "redirect_refused"):
            client.NoRedirect().redirect_request(None, None, 302, "", {}, "https://else.invalid")

    def test_main_never_prints_token_or_invitation(self):
        output, errors = io.StringIO(), io.StringIO()
        with (
            patch.object(client, "connect", side_effect=client.ConnectError("network_unavailable")),
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            self.assertEqual(client.main(["--agent", "claude", "--link", LINK]), 1)
        self.assertNotIn(INVITATION, output.getvalue() + errors.getvalue())
        self.assertIn("network_unavailable", errors.getvalue())

    def test_stdin_json_reports_first_use_steps_without_configuration_details(self):
        for agent, automation, status, mcp, readiness in (
            (
                "codex",
                {"status": "configured", "host_review_required": True},
                "pending_host_trust",
                "configured",
                "pending_host_trust",
            ),
            (
                "claude",
                {"status": "configured", "host_review_required": False},
                "pending_host_reload",
                "configured",
                "hooks_installed",
            ),
            (
                "claude",
                {"status": "automation_runtime_unavailable"},
                "mcp_configured",
                "configured",
                "not_configured",
            ),
            (
                "hermes",
                {"status": "unsupported_agent"},
                "mcp_configured",
                "configured",
                "unsupported",
            ),
            (
                "generic",
                {"status": "unsupported_agent"},
                "manual_import_required",
                "manual_import_required",
                "unsupported",
            ),
        ):
            with self.subTest(agent=agent, readiness=readiness):
                result = {
                    "status": "configured",
                    "automation": automation,
                    "private_state": LINK,
                    "remote_verified": True,
                    "host_connection_verified": False,
                    "host_reload_required": True,
                }
                output, errors = io.StringIO(), io.StringIO()
                with (
                    io.TextIOWrapper(io.BytesIO((LINK + "\r\n").encode())) as stream,
                    patch.object(client.sys, "stdin", stream),
                    patch.object(client, "connect", return_value=result) as connect,
                    contextlib.redirect_stdout(output),
                    contextlib.redirect_stderr(errors),
                ):
                    self.assertEqual(
                        client.main(["--agent", agent, "--link-stdin", "--json-status"]), 0
                    )
                connect.assert_called_once_with(
                    LINK, agent, home=None, network="auto", workspace=None, managed_workspace=False
                )
                report = json.loads(output.getvalue())
                self.assertEqual(
                    (report["status"], report["mcp"], report["automation"]),
                    (status, mcp, readiness),
                )
                self.assertTrue(report["remote_verified"])
                self.assertFalse(report["host_connection_verified"])
                self.assertNotIn(INVITATION, output.getvalue() + errors.getvalue())
                self.assertEqual(errors.getvalue(), "")

    def test_stdin_reads_the_same_link_after_a_windows_utf8_bom(self):
        with (
            io.TextIOWrapper(io.BytesIO(BOM_UTF8 + (LINK + "\r\n").encode())) as stream,
            patch.object(client.sys, "stdin", stream),
        ):
            self.assertEqual(client.read_link_stdin(), LINK)

    def test_stdin_rejects_unbounded_or_multiline_input_before_pairing(self):
        for data in (
            b"",
            (LINK + "\n" + LINK).encode(),
            b"x" * (client.MAX_LINK_BYTES + 1),
            BOM_UTF8 + b"x" * (client.MAX_LINK_BYTES + 1),
            BOM_UTF8 + BOM_UTF8 + LINK.encode(),
        ):
            with (
                self.subTest(length=len(data)),
                io.TextIOWrapper(io.BytesIO(data)) as stream,
                patch.object(client.sys, "stdin", stream),
                patch.object(client, "connect") as connect,
                contextlib.redirect_stdout(io.StringIO()) as output,
            ):
                self.assertEqual(
                    client.main(["--agent", "codex", "--link-stdin", "--json-status"]), 1
                )
                self.assertEqual(json.loads(output.getvalue())["error"], "invalid_link_input")
            connect.assert_not_called()

    def test_json_failure_does_not_pass_through_error_text(self):
        with (
            patch.object(client, "connect", side_effect=client.ConnectError(LINK)),
            contextlib.redirect_stdout(io.StringIO()) as output,
            contextlib.redirect_stderr(io.StringIO()) as errors,
        ):
            self.assertEqual(client.main(["--agent", "codex", "--link", LINK, "--json-status"]), 1)
        self.assertEqual(json.loads(output.getvalue())["error"], "connection_failed")
        self.assertNotIn(INVITATION, output.getvalue() + errors.getvalue())

    def test_failed_acl_refuses_file(self):
        with patch.object(client, "_windows_security_api", side_effect=OSError("unavailable")):
            with self.assertRaisesRegex(client.ConnectError, "private_acl_unavailable"):
                client.windows_acl(self.home)

    def test_antigravity_and_t3_alias_install_stdio_mcp_without_token_and_bridge_http(self):
        import http.server
        import subprocess
        import threading

        received = []

        class McpHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path != "/healthz":
                    self.send_response(404)
                    self.end_headers()
                    return
                body = b'{"status":"ok"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length))
                received.append((self.path, self.headers.get("Authorization", ""), payload))
                if "id" not in payload or payload["id"] is None:
                    self.send_response(202)
                    self.end_headers()
                    return
                reply = {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {"ok": True, "method": payload["method"]},
                }
                body = json.dumps(reply).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        for agent_arg in ("antigravity", "t3-code"):
            with self.subTest(agent=agent_arg), tempfile.TemporaryDirectory() as isolated:
                remote = FakeRemote()
                home = Path(isolated).resolve() / "home with spaces"
                home.mkdir(mode=0o700)
                config = home / ".gemini/config/mcp_config.json"
                config.parent.mkdir(parents=True)
                original = b'{"mcpServers":{"existing":{"command":"old-mcp"}}}\n'
                config.write_bytes(original)
                result = client.connect(LINK, agent_arg, home=home, remote_factory=remote)
                self.assertEqual(result["agent"], "antigravity")
                parsed = json.loads(config.read_text(encoding="utf-8"))
                self.assertEqual(parsed["mcpServers"]["existing"], {"command": "old-mcp"})
                entry = parsed["mcpServers"][result["server"]]
                self.assertNotIn("headers", entry)
                self.assertNotIn("url", entry)
                self.assertNotIn("cmhdev_v1_", config.read_text(encoding="utf-8"))
                self.assertEqual(entry["args"][0], "-I")
                self.assertEqual(entry["args"][2], "mcp-stdio")
                bridge_path = Path(entry["args"][1])
                client.check_private(bridge_path)
                self.assertTrue(
                    any(p.name == "SKILL.md" for p in (home / ".gemini/config/skills").rglob("*"))
                )

                # Re-running must be idempotent without re-claiming.
                before = config.stat().st_mtime_ns
                client.connect(LINK, agent_arg, home=home, remote_factory=remote)
                self.assertEqual(before, config.stat().st_mtime_ns)

                # Point pending origin at an HTTP MCP endpoint and exercise stdio bridge.
                server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), McpHandler)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    pending_path = Path(result["private_state"]) / "pending.json"
                    pending_data = json.loads(pending_path.read_text(encoding="utf-8"))
                    local_origin = f"http://127.0.0.1:{server.server_port}"
                    pending_data["origin"] = local_origin
                    pending_data["bundle"]["origin"] = local_origin
                    pending_path.write_bytes(client.json_bytes(pending_data))
                    received.clear()
                    proc = subprocess.run(
                        [entry["command"], *entry["args"]],
                        input=(
                            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
                            + "\n"
                            + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"})
                            + "\n"
                            + json.dumps(
                                {
                                    "jsonrpc": "2.0",
                                    "id": 2,
                                    "method": "tools/call",
                                    "params": {"name": "memory_status", "arguments": {}},
                                }
                            )
                            + "\n"
                        ),
                        text=True,
                        capture_output=True,
                        timeout=15,
                        check=True,
                    )
                    lines = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
                    self.assertEqual(
                        lines,
                        [
                            {
                                "jsonrpc": "2.0",
                                "id": 1,
                                "result": {"ok": True, "method": "initialize"},
                            },
                            {
                                "jsonrpc": "2.0",
                                "id": 2,
                                "result": {"ok": True, "method": "tools/call"},
                            },
                        ],
                    )
                    self.assertEqual(len(received), 3)
                    for path_seen, auth_seen, _ in received:
                        self.assertEqual(path_seen, "/hub/v1/mcp/" + BUNDLE["source_id"])
                        self.assertTrue(auth_seen.startswith("Bearer cmhdev_v1_"))
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(timeout=5)

    def test_antigravity_automation_does_not_require_codex_trust(self):
        project = self.home / "agy workspace"
        project.mkdir()
        executable = self.home / "stable runtime/cloud-memory-setup"
        real_run = client.subprocess.run

        def run(command, **options):
            if command[0] != str(executable):
                return real_run(command, **options)
            if command[-1] == "--help":
                return client.subprocess.CompletedProcess(command, 0, stdout=b"")
            self.assertEqual(
                command,
                [
                    str(executable),
                    "automation",
                    "--agent",
                    "antigravity",
                    "--workspace",
                    str(project),
                ],
            )
            return client.subprocess.CompletedProcess(
                command, 0, stdout=b'{"status":"configured","background_delivery":"running"}'
            )

        with (
            patch.object(client, "installed_automation_setup", return_value=executable),
            patch.object(client.subprocess, "run", side_effect=run),
        ):
            result = client.connect(
                LINK, "antigravity", home=self.home, remote_factory=self.remote, workspace=project
            )
        self.assertEqual(
            result["automation"],
            {
                "status": "configured",
                "background_delivery": "running",
                "host_review_required": False,
                "host_verified": False,
                "workspace": str(project),
            },
        )


if __name__ == "__main__":
    unittest.main()
