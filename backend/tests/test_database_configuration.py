"""Hosted database configuration must not fall back to a function's localhost."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]


class DatabaseConfigurationTests(unittest.TestCase):
    def run_configuration_probe(self, code, **overrides):
        with tempfile.NamedTemporaryFile() as empty_env:
            env = os.environ.copy()
            env.update(
                {
                    "PYTHONPATH": str(BACKEND_ROOT),
                    "PYTHON_DOTENV_DISABLED": "true",
                    "EPISTEME_ENV_FILE": empty_env.name,
                    "VERCEL": "1",
                }
            )
            for name in ("DATABASE_URL", "POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB"):
                env.pop(name, None)
            env.update(overrides)
            return subprocess.run(
                [sys.executable, "-c", code],
                cwd=BACKEND_ROOT,
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )

    def test_hosted_function_without_database_url_has_no_localhost_fallback(self):
        result = self.run_configuration_probe(
            "from app.db import DATABASE_URL, engine, SessionLocal; assert DATABASE_URL is None; assert engine is None; assert SessionLocal is None"
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_postgres_provider_url_uses_psycopg_v3_and_small_serverless_pool(self):
        result = self.run_configuration_probe(
            "from app.db import DATABASE_URL, engine; assert DATABASE_URL.startswith('postgresql+psycopg://'); assert engine.pool.size() == 1; assert engine.pool._max_overflow == 0",
            DATABASE_URL="postgres://test:secret@db.example.invalid/research?sslmode=require",
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
