"""Cooperative pause at query boundaries, including retries and image workers."""
from contextlib import contextmanager
from contextvars import ContextVar
import threading


class QueryControl:
    def __init__(self):
        self.ready = threading.Event()
        self.ready.set()

    def pause(self):
        self.ready.clear()

    def resume(self):
        self.ready.set()

    def checkpoint(self):
        self.ready.wait()


_active = ContextVar('syncade_query_control', default=None)


def current_control():
    return _active.get()


def bind_control(control):
    _active.set(control)


def checkpoint():
    control = current_control()
    if control is not None:
        control.checkpoint()


@contextmanager
def controlled_queries(control):
    token = _active.set(control)
    try:
        yield
    finally:
        _active.reset(token)
