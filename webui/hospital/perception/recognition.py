"""Knowing WHICH station the robot is parked at -- by SEEING it, not assuming it.

The robot localises along a leg by counting features, but that is dead-reckoning:
one miscount and it is lost. Recognising the station on arrival gives GROUND TRUTH
-- an independent check that "I really am at Room B" -- and it is the hook that
lets a dispatcher send the robot to any room by name.

Recognition happens AT the station (parked at the dead-end), where a marker is
right in front of the camera -- it is a close-range read, not a look down the
corridor, so the camera's field of view is not a limitation.

Two real-world implementations fit behind the same tiny ``read()`` interface:

  * COLOUR card -- grab a camera frame, threshold in HSV, pick the nearest known
    colour. Cheap; good for a handful of rooms; sensitive to lighting.
  * ArUco MARKER -- a printed black/white coded square (a "fiducial"). OpenCV's
    ``cv2.aruco`` reads its unique ID (and pose) robustly in varied light. The
    right choice for a big hospital with many rooms; also enables precise docking.

Both return a :class:`StationId`. The simulator supplies its own recogniser that
reads the virtual world, so the dispatcher logic is identical on PC and on the Pi.
"""
from __future__ import annotations

from enum import Enum
from typing import Optional


class StationId(Enum):
    """A place the robot can be dispatched to / recognise."""
    DOCK = "dock"           # charging / home
    PHARMACY = "pharmacy"
    ROOMA = "room_a"
    ROOMB = "room_b"


#: what a coloured card at each station would look like (reference for the colour
#: recogniser, and what the simulator "shows" the robot).
STATION_COLOR = {
    StationId.DOCK: "cyan",
    StationId.PHARMACY: "blue",
    StationId.ROOMB: "green",
    StationId.ROOMA: "yellow",
}

#: if you switch to markers, this is the ID you would print on each room's tag.
STATION_ARUCO_ID = {
    StationId.DOCK: 0,
    StationId.PHARMACY: 1,
    StationId.ROOMA: 2,
    StationId.ROOMB: 3,
}


class Recognizer:
    """Interface: :meth:`read` returns the StationId now seen, or ``None``."""

    def read(self) -> Optional[StationId]:
        raise NotImplementedError


class CameraColorRecognizer(Recognizer):
    """Real-robot recogniser skeleton (colour today, ArUco tomorrow).

    Kept as a documented skeleton because it needs the physical cards/markers and
    lighting to tune. On the Pi you would fill ``read`` with either:

      colour:  frame = camera.read_colour(); hsv = cv2.cvtColor(...);
               pick the STATION whose colour range the frame best matches.
      ArUco:   ids = cv2.aruco.detectMarkers(frame, DICT); map id -> StationId
               via STATION_ARUCO_ID.
    """

    def __init__(self, camera) -> None:
        self._camera = camera

    def read(self) -> Optional[StationId]:  # pragma: no cover - real hardware only
        # frame = self._camera.read_gray()   # (real code reads colour / markers)
        # ... classify to a StationId ...
        return None
