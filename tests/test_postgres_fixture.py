"""Guardrail tests for the isolated database configuration."""
import unittest
from unittest.mock import patch

from postgres_fixture import test_database_config as database_config


class TestPostgreSQLFixture(unittest.TestCase):
    def test_missing_test_url_does_not_use_production_url(self):
        with patch.dict("os.environ", {"DATABASE_URL": "postgresql://production.example/app"}, clear=True):
            with self.assertRaises(ValueError):
                database_config()

    def test_rejects_nonlocal_or_non_test_databases(self):
        for dsn in (
            "postgresql://eko_ci:test@production.example:5432/eko_testbank_ci",
            "postgresql://eko_ci:test@127.0.0.1:5432/postgres",
            "postgresql://postgres:test@127.0.0.1:5432/eko_testbank_ci",
            "postgresql://eko_ci:test@127.0.0.1:5432/eko_testbank_ci?hostaddr=192.0.2.1",
        ):
            with self.subTest(dsn=dsn), patch.dict("os.environ", {"TEST_DATABASE_URL": dsn}):
                with self.assertRaises(ValueError):
                    database_config()

    def test_accepts_dedicated_local_database(self):
        with patch.dict("os.environ", {"TEST_DATABASE_URL": "postgresql://eko_ci:fake@127.0.0.1:55432/eko_testbank_ci"}):
            config = database_config()
        self.assertEqual(config["hostaddr"], "127.0.0.1")
        self.assertEqual(config["port"], 55432)
        self.assertEqual(config["dbname"], "eko_testbank_ci")
