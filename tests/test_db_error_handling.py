"""Regression tests: never expose raw infrastructure errors to site visitors."""
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import psycopg2
from utils import db_manager as db
from streamlit.testing.v1 import AppTest


class DatabaseErrorHandlingTests(unittest.TestCase):
    def test_pooler_error_is_logged_without_raw_details_or_ui_error(self):
        error = psycopg2.OperationalError(
            "FATAL: (ENOTFOUND) tenant/user postgres.private-project not found at private-host.example"
        )
        with patch.object(db, "DATABASE_URL", "postgresql://example"), \
                patch.object(db, "_get_connection_pool", side_effect=error), \
                patch.object(db.st, "error") as ui_error, \
                self.assertLogs(db.logger, "ERROR") as logs:
            self.assertIsNone(db.get_connection())
        ui_error.assert_not_called()
        self.assertIn("tenant/user not found", logs.output[0])
        self.assertNotIn("private-project", logs.output[0])
        self.assertNotIn("private-host", logs.output[0])

    def test_missing_connection_string_is_not_a_browser_error(self):
        with patch.object(db, "DATABASE_URL", None), \
                patch.object(db.st, "error") as ui_error, \
                self.assertLogs(db.logger, "ERROR"):
            self.assertFalse(db.init_db())
            self.assertIsNone(db.get_connection())
        ui_error.assert_not_called()

    def test_failed_initialization_is_retried(self):
        db._init_db_once.clear()
        cursor = MagicMock()
        connection = MagicMock()
        connection.cursor.return_value = cursor
        try:
            with patch.object(db, "DATABASE_URL", "postgresql://test-recovery"), \
                    patch.object(db, "get_connection", side_effect=[None, connection]), \
                    patch.object(db, "release_connection"):
                self.assertFalse(db.init_db())
                self.assertTrue(db.init_db())
                self.assertTrue(db.init_db())
                self.assertEqual(cursor.execute.call_count, 4)
        finally:
            db._init_db_once.clear()

    def test_registration_error_returns_generic_result(self):
        with patch.object(db, "db_cursor", side_effect=ValueError("private SQL contents")), \
                self.assertLogs(db.logger, "ERROR") as logs:
            self.assertEqual(db.add_user("u", "x@example.test", "password"), "db_error")
        self.assertNotIn("private SQL contents", logs.output[0])


    def test_outage_ui_keeps_guest_content_available(self):
        db._init_db_once.clear()
        try:
            with patch.object(db, "DATABASE_URL", "postgresql://test-outage"), \
                    patch.object(db, "_get_connection_pool", side_effect=psycopg2.OperationalError("FATAL: (ENOTFOUND) tenant/user postgres.private-project not found")):
                app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run(timeout=30)
                self.assertFalse(app.exception)
                self.assertFalse(app.error)
                self.assertTrue(any("geçici olarak kullanılamıyor" in item.value for item in app.sidebar.info))
                buttons = {button.label: button.disabled for button in app.sidebar.button}
                for label in ("Giriş Yap", "Kayıt Ol", "Kod Gönder"):
                    self.assertTrue(buttons[label])
                self.assertTrue(any("📝 Quiz Çöz" in radio.options and "📊 Ders Slaytları" in radio.options for radio in app.sidebar.radio))
        finally:
            db._init_db_once.clear()


if __name__ == "__main__":
    unittest.main()
