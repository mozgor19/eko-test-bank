"""Isolated PostgreSQL fixture: never connect to the production database."""
import os
import unittest
from contextlib import closing
from unittest.mock import patch
from uuid import uuid4

import psycopg2
from psycopg2 import pool, sql
from psycopg2.extensions import parse_dsn


def test_database_config():
    """Accept only the dedicated local CI database, not DATABASE_URL."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        raise ValueError("TEST_DATABASE_URL must point to the local CI PostgreSQL database.")
    try:
        config = parse_dsn(dsn)
        port = int(config.get("port", "5432"))
    except (psycopg2.Error, ValueError):
        raise ValueError("Invalid TEST_DATABASE_URL.") from None
    if (
        set(config) - {"host", "port", "dbname", "user", "password"}
        or config.get("host") != "127.0.0.1"
        or config.get("dbname") != "eko_testbank_ci"
        or config.get("user") != "eko_ci"
        or not config.get("password")
        or not 1 <= port <= 65535
    ):
        raise ValueError("Tests require the dedicated localhost eko_testbank_ci database and eko_ci user.")
    # Explicit options: no external Supabase credentials or SSL changes to the app.
    return {
        **config,
        "port": port,
        "hostaddr": "127.0.0.1",
        "sslmode": "disable",
        "connect_timeout": 5,
    }


class PostgreSQLTestCase(unittest.TestCase):
    def setUp(self):
        from utils import db_manager as db

        config = test_database_config()
        schema = f"eko_ci_{uuid4().hex}"

        def execute_schema(query):
            with closing(psycopg2.connect(**config)) as conn:
                with conn:
                    with conn.cursor() as cursor:
                        cursor.execute(sql.SQL(query).format(sql.Identifier(schema)))

        execute_schema("CREATE SCHEMA {}")
        # Only the uniquely named schema created by this test is ever removed.
        self.addCleanup(execute_schema, "DROP SCHEMA {} CASCADE")
        local_pool = pool.ThreadedConnectionPool(
            minconn=1, maxconn=5, options=f"-c search_path={schema}", **config
        )
        self.addCleanup(local_pool.closeall)

        for name, value in (
            ("DATABASE_URL", os.environ["TEST_DATABASE_URL"]),
            ("_get_connection_pool", lambda _url: local_pool),
            ("_get_direct_pool", lambda: local_pool),
        ):
            mock = patch.object(db, name, value)
            mock.start()
            self.addCleanup(mock.stop)

        db._init_db_once.clear()
        self.addCleanup(db._init_db_once.clear)
        self.assertTrue(db.init_db(), "The test database could not be initialized.")
        # In the app the first registered user becomes admin, not a regular user.
        self.assertEqual(db.add_user("ci_admin", "admin@example.test", "AdminPassword123"), "success")
        self.assertEqual(db.login_user("ci_admin", "AdminPassword123"), "admin")
