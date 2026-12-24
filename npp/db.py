# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
import configparser
import os
import threading

import pymysql

from npp import settings

# a tool gets 10 connections, some stay free for the job
slots = threading.BoundedSemaphore(7)


class Busy(Exception):
    pass


class TooSlow(Exception):
    pass


def login():
    user, password = os.environ.get("TOOL_REPLICA_USER"), os.environ.get("TOOL_REPLICA_PASSWORD")
    if not user:
        # only the bastion has this file
        cnf = configparser.ConfigParser()
        cnf.read(os.path.expanduser("~/replica.my.cnf"))
        user, password = (cnf["client"][k].strip("'\"") for k in ("user", "password"))
    return {"user": user, "password": password}


def text(value):
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else value


def query(sql, values=None, slow=False):
    # names and titles are binary in the replicas, they come back as normal text
    limit = 240 if slow else 50
    if not slots.acquire(timeout=20):
        raise Busy
    try:
        conn = pymysql.connect(
            host=settings.slow_host if slow else settings.web_host, database=settings.database, charset="utf8mb4",
            connect_timeout=10, read_timeout=limit + 10, write_timeout=30, **login(),
        )
        try:
            with conn.cursor(pymysql.cursors.DictCursor) as cur:
                cur.execute(f"SET SESSION max_statement_time = {limit}")
                cur.execute(sql, values)
                return [{k: text(v) for k, v in row.items()} for row in cur.fetchall()]
        except pymysql.err.OperationalError as e:
            # 1969 is max_statement_time, 2013 a lost connection
            if e.args[0] in (1969, 2013):
                raise TooSlow from e
            raise
        finally:
            try:
                conn.close()
            except pymysql.Error:
                pass
    finally:
        slots.release()


def parts(values, size=2000):
    values = list(values)
    return [values[i:i + size] for i in range(0, len(values), size)]
