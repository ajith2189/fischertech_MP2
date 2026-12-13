"""
jobs.py - one agent run at a time, in a background thread, shared by all GUI pages.

The thread keeps running when the page is reloaded or another page is opened,
so a CODESYS run is never cut off by a click.
"""

import threading
import time

import streamlit as st

from orchestrator import run


class Job:
    def __init__(self, request: str, **kwargs):
        self.request = request
        self.log: list[str] = []
        self.result: dict | None = None
        self.error: str | None = None
        self.started = time.time()
        self.thread = threading.Thread(target=self._work, kwargs=kwargs, daemon=True)
        self.thread.start()

    def _work(self, **kwargs) -> None:
        try:
            self.result = run(self.request, log=self.log.append, **kwargs)
        except Exception as e:  # noqa: BLE001 - shown in the GUI instead of being lost
            self.error = repr(e)

    @property
    def running(self) -> bool:
        return self.thread.is_alive()


@st.cache_resource
def store() -> dict:
    """One store for the whole Streamlit server (survives page reloads)."""
    return {"job": None, "lock": threading.Lock()}


def current_job() -> Job | None:
    return store()["job"]


def start_job(request: str, **kwargs) -> bool:
    """Start a run unless one is already going. Returns True if started."""
    s = store()
    with s["lock"]:
        if s["job"] is not None and s["job"].running:
            return False
        s["job"] = Job(request, **kwargs)
        return True
