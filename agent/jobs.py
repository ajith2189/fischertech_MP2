"""
jobs.py - one CODESYS job at a time, in a background thread, shared by all GUI pages.

The thread keeps running when the page is reloaded or another page is opened,
so a CODESYS run is never cut off by a click.
Kinds: "run" (Generate page: orchestrator.run) and "simulate" (Simulation page: simulate_code).
"""

import threading
import time

import streamlit as st

from orchestrator import run, simulate_code


class Job:
    def __init__(self, request: str, kind: str = "run", **kwargs):
        self.request = request
        self.kind = kind
        self.log: list[str] = []
        self.result: dict | None = None
        self.error: str | None = None
        self.started = time.time()
        self.thread = threading.Thread(target=self._work, kwargs=kwargs, daemon=True)
        self.thread.start()

    def _work(self, **kwargs) -> None:
        try:
            if self.kind == "simulate":
                self.result = simulate_code(log=self.log.append, **kwargs)
            elif self.kind in ("dryrun", "deploy", "rollback"):
                import deploy
                fn = {"dryrun": deploy.dry_run, "deploy": deploy.deploy, "rollback": deploy.rollback}[self.kind]
                self.result = fn(log=self.log.append, **kwargs)
            else:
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


def start_job(request: str, kind: str = "run", **kwargs) -> bool:
    """Start a job unless one is already going (CODESYS can run only once). Returns True if started."""
    s = store()
    with s["lock"]:
        if s["job"] is not None and s["job"].running:
            return False
        s["job"] = Job(request, kind, **kwargs)
        return True
