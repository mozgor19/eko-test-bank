"""Run every test against the isolated CI database; failures fail the workflow."""
import os
import sys
import unittest
from pathlib import Path

from postgres_fixture import test_database_config


def main():
    try:
        test_database_config()
    except ValueError as exc:
        print(f"Test configuration error: {exc}", file=sys.stderr)
        return 1

    # Set before discovery imports db_manager; never read production credentials.
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    suite = unittest.defaultTestLoader.discover(str(root / "tests"), pattern="test_*.py")
    print("🔍 OTOMATİK TESTLER BAŞLATILIYOR...", flush=True)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
