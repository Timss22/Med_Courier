"""Job board: how the WebUI hands jobs to the running Dispatcher.

The framework runs an experiment as a SEPARATE PROCESS from the web server
(server.py -> runner.py -> subprocess), so browser buttons cannot call the
dispatcher directly. Instead the two sides share a tiny JSON file next to the
code:

  * the server WRITES a command when an operator presses a button
    (``POST /dispatch/job/<n>`` or ``POST /dispatch/confirm``), and
  * the dispatcher POLLS for a command newer than the last one it consumed.

The file holds only the LATEST command (a single slot, not a queue): pressing a
new button before the robot consumed the old one simply replaces it, which is the
behaviour an operator expects. Writes are atomic (temp file + ``os.replace``), so
the poller can never read a half-written command.

A :class:`JobBoard` snapshots the current sequence number when constructed, so a
freshly started dispatcher ignores stale button presses from before its run.

``JOB_MENU`` is the single source of truth for the pharmacy dispatch options --
the simulator's console menu and the WebUI both render it, so they can never
drift apart. Every option is room -> anchor (pharmacy/dock), so the house rule
"never room -> room" holds by construction.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .perception.recognition import StationId

#: the four dispatch options offered at the pharmacy (label, itinerary)
JOB_MENU: List[Tuple[str, List[StationId]]] = [
    ("Room A, then charging",         [StationId.ROOMA, StationId.DOCK]),
    ("Room B, then charging",         [StationId.ROOMB, StationId.DOCK]),
    ("Room A, then back to pharmacy", [StationId.ROOMA, StationId.PHARMACY]),
    ("Room B, then back to pharmacy", [StationId.ROOMB, StationId.PHARMACY]),
]

#: job value meaning "no more deliveries -- go park at the charging dock"
CHARGE = "charge"

#: the shared command file lives beside server.py (the webui/ folder)
DEFAULT_BOARD_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "dispatch_cmd.json")


class JobBoard:
    """One slot of operator command, shared between two processes via a file."""

    def __init__(self, path: str = DEFAULT_BOARD_PATH) -> None:
        self._path = path
        # start "caught up": commands posted before we existed are stale
        self._consumed = self._current_seq()

    # -- file primitives --
    def _read(self) -> Optional[Dict[str, Any]]:
        try:
            with open(self._path) as f:
                return json.load(f)
        except (IOError, OSError, ValueError):
            return None                     # no file yet / mid-replace / corrupt

    def _current_seq(self) -> int:
        cmd = self._read()
        return int(cmd["seq"]) if cmd else 0

    # -- producer side (the web server) --
    def post(self, kind: str, value: Any = None) -> Dict[str, Any]:
        """Publish a command, replacing whatever was in the slot."""
        cmd = {"seq": self._current_seq() + 1, "kind": kind,
               "value": value, "t": time.time()}
        tmp = self._path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(cmd, f)
        os.replace(tmp, self._path)         # atomic on POSIX and Windows
        return cmd

    # -- consumer side (the dispatcher) --
    def poll(self, kinds: Iterable[str]) -> Optional[Dict[str, Any]]:
        """Return a new command of one of ``kinds``, else None.

        A command is returned at most once (it is marked consumed). A new command
        of a *different* kind is left un-consumed so the poller interested in it
        still sees it.
        """
        cmd = self._read()
        if not cmd or int(cmd["seq"]) <= self._consumed:
            return None
        if cmd["kind"] not in kinds:
            return None
        self._consumed = int(cmd["seq"])
        return cmd
