import sqlite3
from contextlib import contextmanager


LOCAL_POSTGRES = "host=127.0.0.1 port=5432 dbname=fanyoupu user=postgres connect_timeout=5"
TABLES = {
    "reunion_shares": ("token", "body"),
    "guests": ("id", "token_hash", "state", "created"),
    "wechat_accounts": ("app_id", "open_id", "user_id"),
    "wechat_sessions": ("token_hash", "expires", "user_id"),
    "generated_recipes": ("id", "owner_id", "name", "body"),
    "mimo_usage": ("request_id", "account", "day", "micro_yuan"),
    "recipe_shares": ("id", "owner_id", "source", "body", "token", "created"),
}
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS reunion_shares (
        token TEXT PRIMARY KEY, body TEXT NOT NULL UNIQUE
    )""",
    """CREATE TABLE IF NOT EXISTS guests (
        id TEXT PRIMARY KEY, token_hash TEXT UNIQUE NOT NULL,
        state TEXT NOT NULL, created BIGINT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS wechat_accounts (
        app_id TEXT NOT NULL, open_id TEXT NOT NULL,
        user_id TEXT UNIQUE NOT NULL REFERENCES guests(id) ON DELETE CASCADE,
        PRIMARY KEY (app_id, open_id)
    )""",
    """CREATE TABLE IF NOT EXISTS wechat_sessions (
        token_hash TEXT PRIMARY KEY, expires BIGINT NOT NULL,
        user_id TEXT NOT NULL REFERENCES wechat_accounts(user_id) ON DELETE CASCADE
    )""",
    "CREATE INDEX IF NOT EXISTS wechat_sessions_user ON wechat_sessions(user_id)",
    """CREATE TABLE IF NOT EXISTS generated_recipes (
        id TEXT PRIMARY KEY, owner_id TEXT REFERENCES wechat_accounts(user_id) ON DELETE CASCADE,
        name TEXT NOT NULL, body TEXT NOT NULL, UNIQUE(owner_id, name)
    )""",
    """CREATE UNIQUE INDEX IF NOT EXISTS published_recipe_name
       ON generated_recipes(name) WHERE owner_id IS NULL""",
    """CREATE TABLE IF NOT EXISTS recipe_shares (
        id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES wechat_accounts(user_id) ON DELETE CASCADE,
        source TEXT NOT NULL, body TEXT NOT NULL, token TEXT UNIQUE, created BIGINT NOT NULL,
        UNIQUE(owner_id, source)
    )""",
    """CREATE TABLE IF NOT EXISTS mimo_usage (
        request_id TEXT PRIMARY KEY, account TEXT NOT NULL,
        day TEXT NOT NULL, micro_yuan BIGINT NOT NULL
    )""",
)


def initialize(connection):
    for statement in SCHEMA:
        connection.execute(statement)


def postgres_connect(dsn, **kwargs):
    import psycopg
    from psycopg.rows import dict_row

    return psycopg.connect(dsn, row_factory=dict_row, **kwargs)


class PostgresConnection:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, query, params=()):
        return self.connection.execute(query.replace("?", "%s"), params)


@contextmanager
def connect(sqlite_path, postgres_dsn, write=False):
    if postgres_dsn:
        with postgres_connect(postgres_dsn) as connection:
            yield PostgresConnection(connection)
        return

    connection = sqlite3.connect(sqlite_path, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        initialize(connection)
        connection.commit()
        if write:
            connection.execute("BEGIN IMMEDIATE")
        with connection:
            yield connection
    finally:
        connection.close()
