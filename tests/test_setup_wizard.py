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

    def test_english_location_menu_and_validation(self):
        connector = install_hub.load_connector()
        with (
            patch("builtins.input", side_effect=["x", "1"]),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            location = setup_wizard.choose_location(install_hub, connector, None, lang="en")
        self.assertEqual(setup_wizard.deploy_options(location), ["--local"])
        lines = output.getvalue().splitlines()
        self.assertEqual(
            lines,
            ["1 Local Docker deployment", "2 NAS deployment", "q Quit", "Enter 1, 2, or q."],
        )

    def test_language_resolution_and_fallback(self):
        self.assertEqual(setup_wizard.resolve_lang(env={}), "zh-CN")
        self.assertEqual(setup_wizard.resolve_lang(env={"CMH_LANG": "en_US"}), "en")
        self.assertEqual(setup_wizard.resolve_lang(cli_lang="en", env={"CMH_LANG": "zh"}), "en")
        self.assertEqual(setup_wizard.wizard_text("en", "nonexistent_key"), "nonexistent_key")
        setup_wizard.WIZARD_MESSAGES["zh-CN"]["_only_zh_test"] = "中文回退"
        try:
            self.assertEqual(setup_wizard.wizard_text("en", "_only_zh_test"), "中文回退")
        finally:
            setup_wizard.WIZARD_MESSAGES["zh-CN"].pop("_only_zh_test", None)

    def test_cli_lang_flag_and_invalid_lang_exit_cleanly(self):
        with (
            patch.object(install_hub, "main", return_value=0) as installer_main,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(setup_wizard.main(["--lang", "en", "--help"]), 0)
        installer_main.assert_called_once_with(["--help"])

        with contextlib.redirect_stdout(io.StringIO()) as err_out:
            self.assertEqual(setup_wizard.main(["--lang", "fr"]), 2)
        self.assertIn("Unsupported language: fr", err_out.getvalue())
        self.assertIn("不支持的语言参数：fr", err_out.getvalue())
