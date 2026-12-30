"""Static regression checks for the Windows 11 / Python 3.14 installation contract.

These tests do not execute Windows batch scripts; a clean Windows 11 machine
is still required for end-to-end installation and optional wheel validation.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class InstallationTests(unittest.TestCase):
    def test_setup_uses_local_python314(self):
        setup = (ROOT / "setup.bat").read_text()
        self.assertIn("py -3.14 -m venv", setup)
        self.assertIn('python -m venv ".venv"', setup)
        self.assertIn("sys.version_info[:2]==(3,14)", setup)
        self.assertIn("struct.calcsize('P')==8", setup)
        self.assertIn("sys.prefix!=sys.base_prefix", setup)
        self.assertNotIn("py -3.12", setup)
        self.assertNotIn("py -3.11", setup)
        self.assertNotIn("AI_Music_Video_Creator_v2.0", setup)
        self.assertNotIn("AI_Music_Video_Creator_v2.1", setup)

    def test_start_creates_environment_without_older_releases(self):
        start = (ROOT / "start.bat").read_text()
        self.assertIn("call setup.bat", start)
        self.assertIn("if errorlevel 1 goto failed", start)
        self.assertIn(r'".venv\Scripts\python.exe" app.py', start)
        self.assertNotIn(r"..\AI_Music_Video_Creator", start)

    def test_whisper_is_optional_and_isolated(self):
        install = (ROOT / "install_whisper.bat").read_text()
        requirements = (ROOT / "requirements-whisper.txt").read_text()
        self.assertIn("call setup.bat", install)
        self.assertIn(r'".venv\Scripts\python.exe" -m pip install', install)
        self.assertIn("requirements-whisper.txt", install)
        self.assertIn("faster-whisper", requirements)
        self.assertIn("numpy", requirements)
        self.assertNotIn("pip install", (ROOT / "setup.bat").read_text())

if __name__ == "__main__":
    unittest.main()
