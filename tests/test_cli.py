from __future__ import annotations

import argparse
import os
import subprocess
import unittest
from unittest import mock

from smartcam_local.cli import resolve_password


class CliTests(unittest.TestCase):
    def test_resolve_password_prefers_explicit_password(self) -> None:
        args = argparse.Namespace(
            password="direct",
            password_env="SMARTCAM_PASSWORD",
            password_file=None,
            password_command=None,
        )

        self.assertEqual(resolve_password(args), "direct")

    def test_resolve_password_reads_env(self) -> None:
        args = argparse.Namespace(
            password=None,
            password_env="SMARTCAM_PASSWORD",
            password_file=None,
            password_command=None,
        )

        with mock.patch.dict(os.environ, {"SMARTCAM_PASSWORD": "from-env"}):
            self.assertEqual(resolve_password(args), "from-env")

    def test_resolve_password_runs_command_without_shell(self) -> None:
        args = argparse.Namespace(
            password=None,
            password_env="MISSING_SMARTCAM_PASSWORD",
            password_file=None,
            password_command="password-tool camera",
        )

        with mock.patch("subprocess.check_output", return_value="from-command\n") as check:
            self.assertEqual(resolve_password(args), "from-command")

        check.assert_called_once_with(
            ["password-tool", "camera"],
            text=True,
            stderr=subprocess.DEVNULL,
        )


if __name__ == "__main__":
    unittest.main()
