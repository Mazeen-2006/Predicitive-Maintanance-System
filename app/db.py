"""Database connection helpers enforcing per-role MySQL logins and MongoDB access."""

from contextlib import contextmanager
import pymysql
from pymysql.cursors import DictCursor
from pymongo import MongoClient

from app import config

_mongo_client: MongoClient | None = None


def _mysql_connect(user: str, password: str):
    """Open a short-lived MySQL connection with DictCursor and autocommit."""
    return pymysql.connect(
        host=config.MYSQL_HOST,
        port=config.MYSQL_PORT,
        user=user,
        password=password,
        database=config.MYSQL_DB,
        cursorclass=DictCursor,
        autocommit=True,
        charset="utf8mb4",
    )


@contextmanager
def service_conn():
    """Service connection (pdm_user): used only for login checks, worker, and authorized read-only context."""
    conn = _mysql_connect(config.MYSQL_USER, config.MYSQL_PASSWORD)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def supervisor_conn():
    """Supervisor connection: uses the supervisor's restricted DB login."""
    conn = _mysql_connect(config.SUP_DB_USER, config.SUP_DB_PASSWORD)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def technician_conn(username: str):
    """Technician connection: logs into MySQL AS that technician for row-level security."""
    conn = _mysql_connect(username, config.TECH_DB_PASSWORD)
    try:
        yield conn
    finally:
        conn.close()


def mongo():
    """Return the MongoDB database handle (MongoClient manages its own connection pool)."""
    global _mongo_client
    if _mongo_client is None:
        _mongo_client = MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=5000)
    return _mongo_client[config.MONGO_DB]
