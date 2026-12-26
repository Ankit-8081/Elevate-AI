"""Reuses database connections: opening one to Neon costs several round trips.

get_db() returns a connection whose close() hands it back instead of closing it.
"""
import os
import time
from collections import deque

import psycopg2
import psycopg2.extras

MAX_IDLE = 10
CHECK_AFTER = 60  # seconds idle before we test the connection (Neon drops sleeping ones)
_idle = deque()


class _Pooled:
    def __init__(self, conn):
        self._conn = conn

    def __getattr__(self, name):
        if self._conn is None:
            raise psycopg2.InterfaceError("connection already closed")
        return getattr(self._conn, name)

    def close(self):
        conn, self._conn = self._conn, None
        if conn is None or conn.closed:
            return
        try:
            conn.rollback()  # drop anything uncommitted
        except psycopg2.Error:
            conn.close()
            return
        if len(_idle) < MAX_IDLE:
            _idle.append((conn, time.monotonic()))
        else:
            conn.close()

    # routes that raise before close() still give the connection back
    __del__ = close


def _alive(conn) -> bool:
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1")
        conn.rollback()
        return True
    except psycopg2.Error:
        conn.close()
        return False


def get_db():
    while True:
        try:
            conn, since = _idle.pop()
        except IndexError:
            break
        if not conn.closed and (time.monotonic() - since < CHECK_AFTER or _alive(conn)):
            return _Pooled(conn)
    conn = psycopg2.connect(os.getenv("DATABASE_URL"))
    conn.cursor_factory = psycopg2.extras.RealDictCursor
    return _Pooled(conn)
