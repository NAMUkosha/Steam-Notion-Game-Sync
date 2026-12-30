"""Cooperative pause at query boundaries, including retries and image workers."""
from contextlib import contextmanager
from contextvars import ContextVar
import threading
import time


class QueryCancelled(Exception):
    """The user discarded a read-only check."""


class QueryControl:
    def __init__(self):
        self.cancelled = threading.Event()
        self.ready = threading.Event()
        self.ready.set()

    def pause(self):
        self.ready.clear()

    def resume(self):
        self.ready.set()

    def cancel(self):
        self.cancelled.set()
        self.ready.set()

    def checkpoint(self):
        self.ready.wait()
        if self.cancelled.is_set():
            raise QueryCancelled()


_active = ContextVar('syncade_query_control', default=None)


def current_control():
    return _active.get()


def bind_control(control):
    _active.set(control)


def checkpoint():
    control = current_control()
    if control is not None:
        control.checkpoint()


def query_wait(seconds):
    """Allow cancellation even during rate-limit backoff."""
    control = current_control()
    if control is None:
        time.sleep(seconds)
    elif control.cancelled.wait(seconds):
        raise QueryCancelled()


@contextmanager
def controlled_queries(control):
    token = _active.set(control)
    try:
        yield
    finally:
        _active.reset(token)
