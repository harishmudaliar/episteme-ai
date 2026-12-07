"""Prevent divergent credentials in migrations, API and native startup."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class EnvironmentLoading(unittest.TestCase):
    def run_loader(self, files, overrides=None):
        cache = Path(__file__).resolve().parents[2] / '.cache'
        cache.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as directory:
            root = Path(directory)
            app = root / 'backend/app'
            app.mkdir(parents=True)
            shutil.copyfile(Path(__file__).resolve().parents[1] / 'app/config.py', app / 'config.py')
            for name, value in files.items():
                (root / name).write_text(value, encoding='utf-8')
            env = {k: v for k, v in os.environ.items()
                   if k not in ('EPISTEME_ENV_FILE', 'EPISTEME_CONFIG_TEST')}
            env.update(overrides or {})
            result = subprocess.run([sys.executable, '-c',
                "import runpy,os;runpy.run_path('backend/app/config.py');print(os.getenv('EPISTEME_CONFIG_TEST','missing'))"],
                cwd=root, env=env, text=True, capture_output=True, check=True)
            return result.stdout.strip()

    def test_backend_secret_source_precedes_empty_or_stale_root_file(self):
        self.assertEqual(self.run_loader({'.env': 'EPISTEME_CONFIG_TEST=stale',
                                         'backend/.env': 'EPISTEME_CONFIG_TEST=current'}), 'current')

    def test_explicit_process_configuration_wins(self):
        self.assertEqual(self.run_loader({'backend/.env': 'EPISTEME_CONFIG_TEST=file'},
                         {'EPISTEME_CONFIG_TEST': 'process'}), 'process')

    def test_root_file_remains_supported_without_backend_file(self):
        self.assertEqual(self.run_loader({'.env': 'EPISTEME_CONFIG_TEST=root'}), 'root')

    def test_explicit_file_wins_over_default_source(self):
        self.assertEqual(self.run_loader({'.env': 'EPISTEME_CONFIG_TEST=explicit',
                                         'backend/.env': 'EPISTEME_CONFIG_TEST=default'},
                         {'EPISTEME_ENV_FILE': '.env'}), 'explicit')
