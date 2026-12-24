# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
import threading
import time
from collections import OrderedDict

from npp import db

most = 200
kept, locks, guard = OrderedDict(), {}, threading.Lock()


def get(key, seconds, make):
    # the same thing is never worked out twice at once, the second one waits for the first
    with guard:
        until, value = kept.get(key, (0, None))
        if until > time.monotonic():
            return value
        lock, waiting = locks.get(key, (threading.Lock(), 0))
        locks[key] = (lock, waiting + 1)
    try:
        if not lock.acquire(timeout=250):
            raise db.Busy
        try:
            with guard:
                until, value = kept.get(key, (0, None))
            if until > time.monotonic():
                return value
            value = make()
            with guard:
                kept.pop(key, None)
                kept[key] = (time.monotonic() + seconds, value)
                while len(kept) > most:
                    kept.popitem(last=False)
            return value
        finally:
            lock.release()
    finally:
        with guard:
            lock, waiting = locks[key]
            if waiting > 1:
                locks[key] = (lock, waiting - 1)
            else:
                del locks[key]
