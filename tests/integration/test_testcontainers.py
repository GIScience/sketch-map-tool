from celery.contrib.testing.tasks import ping  # noqa: F401
from psycopg import Connection

from sketch_map_tool.config import CONFIG
from sketch_map_tool.database import client_celery


def test_testcontainers_postgres():
    conn = CONFIG.postgres_url
    # test that connection string is set and not default
    assert conn != "postgresql://smt:smt@localhost:5432"
    assert conn != ""
    assert conn is not None
    assert isinstance(client_celery.db_conn, Connection)
    query = "SELECT 1;"
    with client_celery.db_conn.cursor() as curs:
        curs.execute(query)
        raw = curs.fetchone()
        assert raw == (1,)


def test_testcontainers_redis():
    conn = CONFIG.broker_url
    # test that connection string is set and not default
    assert conn != "redis://localhost:6379"
    assert conn != ""
    assert conn is not None
