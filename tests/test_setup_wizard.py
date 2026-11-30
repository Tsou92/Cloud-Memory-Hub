"""Check that the wizard delegates each route to its actual dependency boundary."""

import contextlib
import io
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import install_hub, setup_wizard


class SetupWizardTests(unittest.TestCase):
    def test_existing_hub_passes_the_invite_on_stdin_without_docker(self):
        connector = install_hub.load_connector()
        origin = "http://127.0.0.1:8800"
        invite = (
            origin
            + "/hub/connect#pairing_id=4ccdf7fb-136f-4604-acc2-941049152653&secret="
            + "a" * 43
        )
        remote = SimpleNamespace(network_status={"action_required": False})
        with (
            patch.object(setup_wizard.getpass, "getpass", return_value=invite),
            patch.object(connector, "Remote", return_value=remote) as health,
            patch.object(setup_wizard, "choose_agent", return_value="generic"),
            patch.object(setup_wizard, "installed_python", return_value="/private/python"),
            patch.object(install_hub, "load_local_installer") as docker,
            patch.object(
                setup_wizard.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)
            ) as launch,
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(setup_wizard.connect_existing(install_hub, connector, Path.home()), 0)
        self.assertNotIn(invite, output.getvalue())
        health.assert_called_once_with(origin)
        self.assertIn("--link-stdin", launch.call_args.args[0])
        self.assertNotIn(invite, launch.call_args.args[0])
        self.assertEqual(launch.call_args.kwargs["input"], (invite + "\n").encode())
        docker.assert_not_called()

    def test_local_preflight_rechecks_after_opening_docker_guide(self):
        docker = SimpleNamespace(LocalInstallError=ValueError)
        with (
            patch.object(install_hub, "main", return_value=1) as preflight,
            patch.object(install_hub, "load_local_installer", return_value=docker),
            patch.object(docker, "Docker", side_effect=[ValueError(), None], create=True) as probe,
            patch.object(setup_wizard.time, "sleep"),
            patch("builtins.input", return_value="o"),
            patch.object(setup_wizard, "open_docker_guide") as guide,
        ):
            self.assertTrue(setup_wizard.wait_for_preflight(install_hub, ["--local"], "local"))
        guide.assert_called_once()
        preflight.assert_called_once_with(["--local", "--preflight"])
        self.assertEqual(probe.call_count, 2)
