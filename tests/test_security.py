import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

from postgres_fixture import PostgreSQLTestCase
from utils import db_manager as db


class TestSecurity(PostgreSQLTestCase):
    def test_sql_injection_login(self):
        """SQL injection ile şifre kontrolü atlanamamalı."""
        self.assertEqual(db.login_user("ci_admin", "AdminPassword123"), "admin")
        self.assertIsNone(db.login_user("ci_admin", "' OR '1'='1"))
        self.assertEqual(db.login_user("ci_admin", "AdminPassword123"), "admin")

    def test_sql_injection_bypass_user(self):
        """Yorum satırı (--) ile şifre kontrolü atlanamamalı."""
        self.assertEqual(db.add_user("kurban", "kurban@mail.com", "gucluSifre123"), "success")
        self.assertEqual(db.login_user("kurban", "gucluSifre123"), "user")
        self.assertIsNone(db.login_user("kurban' --", "rastgele"))

    def test_xss_protection_register(self):
        """Kullanıcı adı ham HTML etkinleştirilmeden gösterilmeli."""
        malicious_user = "<script>alert('HACKED')</script>"
        self.assertEqual(db.add_user(malicious_user, "xss@mail.com", "password123"), "success")
        # Data storage and safe display are separate concerns.
        with db.db_cursor() as cursor:
            cursor.execute("SELECT username FROM users WHERE email = %s", ("xss@mail.com",))
            self.assertEqual(cursor.fetchone()[0], malicious_user)

        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run(timeout=30)
        self.assertFalse(app.exception)
        app.text_input(key="l_u").set_value(malicious_user)
        app.text_input(key="l_p").set_value("password123")
        next(button for button in app.sidebar.button if button.label == "Giriş Yap").click()
        app.run(timeout=30)
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["username"], malicious_user)
        # Streamlit's success alert renders Markdown without unsafe HTML.
        self.assertTrue(any(malicious_user in item.value for item in app.sidebar.success))
        for item in app.get("markdown"):
            if item.proto.allow_html:
                self.assertNotIn(malicious_user, item.value)

    def test_weak_password_policy(self):
        """Çok kısa şifreler kabul edilmemeli."""
        result = db.add_user("zayifuser", "zayif@mail.com", "123")
        self.assertEqual(result, "pass_len_error")
        self.assertNotIn("zayifuser", db.get_all_users())


if __name__ == "__main__":
    unittest.main()
