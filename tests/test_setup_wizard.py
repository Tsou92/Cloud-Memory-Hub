"""Check that the wizard delegates each route to its actual dependency boundary."""

import contextlib
import io
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import install_hub, setup_wizard


class SetupWizardTests(unittest.TestCase):
    def test_menu_offers_the_two_first_deployment_targets(self):
        connector = install_hub.load_connector()
        with (
            patch("builtins.input", return_value="1"),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            location = setup_wizard.choose_location(install_hub, connector, None)
        self.assertEqual(setup_wizard.deploy_options(location), ["--local"])
        self.assertEqual(
            output.getvalue().splitlines(), ["1 本机 Docker 部署", "2 NAS 部署", "q 退出"]
        )

        with (
            patch("builtins.input", side_effect=["2", "nas-alias", "", ""]),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            location = setup_wizard.choose_location(install_hub, connector, None)
        self.assertEqual(setup_wizard.deploy_options(location), ["--nas", "nas-alias"])

    def test_first_deployment_continues_without_an_installed_agent(self):
        with (
            patch.object(setup_wizard, "available_agents", return_value=[]),
            patch("builtins.input") as prompt,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertIsNone(setup_wizard.choose_agent(Path.home()))
        prompt.assert_not_called()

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
