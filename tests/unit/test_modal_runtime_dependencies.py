"""Regression tests for the shared Modal dependency install gate."""

import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch


root = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "install_modal_runtime_test", root / "deploy/install_modal_runtime.py"
)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class TestModalRuntimeDependencies(unittest.TestCase):
    def test_constrains_frontend_to_existing_backend_versions(self):
        backend = {"numpy": "1.26.4", "scipy": "1.10.1", "en-core-sci-md": "0.5.4", "torch": "2.14.1+cpu", "websockets": "17.2"}
        commands = []

        def record(command, *, check):
            self.assertTrue(check)
            commands.append(command)
            if "install" in command:
                self.assertEqual(command[:5], [sys.executable, "-m", "pip", "install", "--no-cache-dir"])
                self.assertEqual(command[5:8], ["-r", str(root / "frontend/requirements.txt"), "-c"])
                self.assertEqual(Path(command[8]).read_text().splitlines(), [
                    "en-core-sci-md==0.5.4", "numpy==1.26.4", "scipy==1.10.1", "torch==2.14.1+cpu"
                ])

        with patch.object(installer.subprocess, "run", side_effect=record), patch.object(
            installer, "installed_versions", side_effect=[backend, {**backend, "streamlit": "1.64.0", "websockets": "16.0"}]
        ):
            installer.install_dependencies()
        self.assertEqual(len(commands), 3)
        self.assertEqual(commands[0], [sys.executable, "-m", "pip", "check"])
        self.assertEqual(commands[2], commands[0])

    def test_dependency_conflict_stops_the_build(self):
        with patch.object(installer.subprocess, "run", side_effect=[
            None, None, subprocess.CalledProcessError(1, "pip check")
        ]), patch.object(installer, "installed_versions", return_value={"numpy": "1.26.4"}), patch.object(installer, "verify_dependencies") as verify:
            with self.assertRaises(subprocess.CalledProcessError):
                installer.main()
            verify.assert_not_called()

    def test_detects_changed_backend_package(self):
        with patch.object(installer.subprocess, "run"), patch.object(installer, "installed_versions", side_effect=[
            {"numpy": "1.26.4", "scipy": "1.10.1"}, {"numpy": "1.26.4", "scipy": "1.17.1"}
        ]):
            with self.assertRaisesRegex(RuntimeError, "scipy"):
                installer.install_dependencies()


if __name__ == "__main__":
    unittest.main()
