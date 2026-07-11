"""Simulator recogniser: reads which station the virtual robot is parked at.

Stands in for the real camera + colour/ArUco pipeline. On the Pi you would use
``hospital.perception.recognition.CameraColorRecognizer`` instead; the dispatcher
neither knows nor cares which one it holds.
"""
from __future__ import annotations

from typing import Optional

from hospital.perception.recognition import Recognizer, StationId

# sim world station keys -> the shared StationId
_NAME_TO_ID = {
    "DOCK": StationId.DOCK,
    "PHARMACY": StationId.PHARMACY,
    "ROOMA": StationId.ROOMA,
    "ROOMB": StationId.ROOMB,
}


class SimRecognizer(Recognizer):
    """Reports the station the robot is physically at, as if it saw its colour."""

    def __init__(self, world) -> None:
        self._world = world

    def read(self) -> Optional[StationId]:
        name = self._world.current_station()
        if not name:
            return None
        # A real marker also yields a precise pose -> re-dock to kill accumulated
        # drift (see SimWorld.dock_at). This is what keeps many-leg runs reliable.
        self._world.dock_at(name)
        return _NAME_TO_ID.get(name)
