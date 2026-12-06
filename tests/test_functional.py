import unittest

from postgres_fixture import PostgreSQLTestCase
from utils import db_manager as db


class TestFunctional(PostgreSQLTestCase):
    def test_add_user_success(self):
        """Kullanıcı başarıyla oluşturulabiliyor mu?"""
        result = db.add_user("testuser", "testmail@mail.com", "password123")
        self.assertEqual(result, "success")
        self.assertIn("testuser", db.get_all_users())

    def test_add_user_duplicate(self):
        """Aynı isimle iki kullanıcı oluşturulamamalı."""
        self.assertEqual(db.add_user("testuser", "mail1@mail.com", "password123"), "success")
        result = db.add_user("testuser", "mail2@mail.com", "password123")
        self.assertEqual(result, "user_exist_error")

    def test_login_success(self):
        """Doğru şifre ile giriş yapılabiliyor mu?"""
        self.assertEqual(db.add_user("loginuser", "login@mail.com", "password123"), "success")
        self.assertEqual(db.login_user("loginuser", "password123"), "user")

    def test_login_failure(self):
        """Yanlış şifre ile giriş engelleniyor mu?"""
        self.assertEqual(db.add_user("failuser", "fail@mail.com", "password123"), "success")
        self.assertEqual(db.login_user("failuser", "password123"), "user")
        self.assertIsNone(db.login_user("failuser", "wrongpassword"))

    def test_log_mistake(self):
        """Hata kaydı düzgün çalışıyor mu?"""
        username = "ogrenci1"
        self.assertEqual(db.add_user(username, "ogrenci@example.test", "password123"), "success")
        db.log_mistake(username, "Q101", "Chapter 1")
        self.assertEqual(db.get_mistakes(username), [("Q101", "Chapter 1", 1)])
        db.log_mistake(username, "Q101", "Chapter 1")
        self.assertEqual(db.get_mistakes(username), [("Q101", "Chapter 1", 2)])


if __name__ == "__main__":
    unittest.main()
