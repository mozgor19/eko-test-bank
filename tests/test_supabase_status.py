import io
from contextlib import redirect_stdout
import json
import unittest
from unittest.mock import patch
from scripts import check_supabase

REF = "abcdefghijklmnopqrst"


class SupabaseStatusTests(unittest.TestCase):
    def test_only_selected_project(self):
        def fake_open(request, timeout):
            self.assertEqual(request.full_url, "https://api.supabase.com/v1/projects")
            self.assertEqual(request.get_method(), "GET")
            self.assertEqual(request.get_header("Authorization"), "Bearer test-token")
            return io.BytesIO(json.dumps([{"ref": "anotherproject", "status": "ACTIVE_HEALTHY"},
                                          {"ref": REF, "status": "INACTIVE"}]).encode())
        self.assertEqual(check_supabase.check_project_status(REF, "test-token", fake_open), "INACTIVE")

    def test_absent_credentials_fail(self):
        with self.assertRaises(ValueError):
            check_supabase.check_project_status(REF, "")

    def test_unhealthy_or_paused_fail_healthy_passes(self):
        for status, expected in [("ACTIVE_HEALTHY", 0), ("INACTIVE", 1), ("ACTIVE_UNHEALTHY", 1), ("UNKNOWN", 1)]:
            with self.subTest(status=status), patch.dict("os.environ", {"SUPABASE_PROJECT_REF": REF, "SUPABASE_ACCESS_TOKEN": "test-token"}), patch.object(check_supabase, "check_project_status", return_value=status):
                # Expected error messages are part of the mock test, not real
                # GitHub Actions error annotations or live Supabase checks.
                with redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(check_supabase.main(), expected)
                self.assertIn("::error::" if expected else "active and healthy", output.getvalue())


if __name__ == "__main__":
    unittest.main()
