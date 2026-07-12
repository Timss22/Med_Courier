"""Knowing WHICH station the robot is parked at -- by SEEING it, not assuming it.

The robot localises along a leg by counting features, but that is dead-reckoning:
one miscount and it is lost. Recognising the station on arrival gives GROUND TRUTH
-- an independent check that "I really am at Room B" -- and it is the hook that
lets the dispatcher send the robot to any room by name.

Recognition happens AT the station (parked at the dead-end), where a marker is
right in front of the camera -- a close-range read, not a look down the corridor,
so the camera's field of view is not a limitation.

Two real-world implementations sit behind the same tiny ``read()`` interface:

  * COLOUR card (:class:`CameraColorRecognizer`) -- a coloured card at each
    station; classify the camera frame's dominant hue. Cheap, works for a handful
    of rooms; sensitive to lighting.
  * ArUco MARKER (:class:`ArucoRecognizer`) -- a printed black/white coded square
    read by ``cv2.aruco``: gives a unique ID (and pose) robustly in varied light.
    The right choice for a big hospital with many rooms.

The classification maths (hue -> station) is pure Python/numpy, so it unit-tests
on any machine; only the frame *capture* needs cv2 and the Pi. Both recognisers
return ``None`` whenever they cannot see/decide -- and the Dispatcher treats
``None`` as "no marker visible, trust the feature count", so wiring a recogniser
in is always safe even before any cards are mounted.
"""
from __future__ import annotations

import colorsys
from enum import Enum
from typing import Any, Optional

from .. import config


class StationId(Enum):
    """A place the robot can be dispatched to / recognise."""
    DOCK = "dock"           # charging / home
    PHARMACY = "pharmacy"
    ROOMA = "room_a"
    ROOMB = "room_b"


#: the coloured card mounted at each station (also what the simulator "shows").
STATION_COLOR = {
    StationId.DOCK: "cyan",
    StationId.PHARMACY: "blue",
    StationId.ROOMB: "green",
    StationId.ROOMA: "yellow",
}

#: if you switch to markers, print these IDs on each room's tag (DICT_4X4_50).
STATION_ARUCO_ID = {
    StationId.DOCK: 0,
    StationId.PHARMACY: 1,
    StationId.ROOMA: 2,
    StationId.ROOMB: 3,
}

# --- colour classification (pure: numpy/colorsys only, unit-testable) --------

#: reference hue of each card colour, degrees on the 0-360 colour wheel
_NAME_HUE = {"cyan": 180.0, "blue": 240.0, "green": 120.0, "yellow": 60.0}
_REF_HUE = {st: _NAME_HUE[name] for st, name in STATION_COLOR.items()}

HUE_TOLERANCE = 35.0    # max degrees off a reference hue to still count as it
MIN_SATURATION = 0.35   # below this the pixel is grey/white floor, not a card
MIN_VALUE = 0.15        # below this it is too dark to trust


def classify_hsv(hue_deg: float, sat: float, val: float) -> Optional[StationId]:
    """Map one HSV colour to the station whose card it matches, else None."""
    if sat < MIN_SATURATION or val < MIN_VALUE:
        return None                          # not a saturated card colour
    best, best_err = None, 1e9
    for st, ref in _REF_HUE.items():
        err = abs(hue_deg - ref)
        err = min(err, 360.0 - err)          # hue wraps around the wheel
        if err < best_err:
            best, best_err = st, err
    return best if best_err <= HUE_TOLERANCE else None


def classify_bgr_frame(frame: Any, patch: float = 0.5) -> Optional[StationId]:
    """Classify a BGR image (OpenCV order) by the mean colour of its centre patch.

    ``patch`` is the fraction of each dimension used (0.5 = the middle quarter of
    the image), so floor/background around the card is ignored. Pure numpy +
    ``colorsys`` -- no cv2 -- so it tests on any machine with synthetic frames.
    """
    h, w = frame.shape[0], frame.shape[1]
    ph = max(1, int(h * patch / 2))
    pw = max(1, int(w * patch / 2))
    cy, cx = h // 2, w // 2
    region = frame[cy - ph:cy + ph, cx - pw:cx + pw]
    b = float(region[..., 0].mean()) / 255.0
    g = float(region[..., 1].mean()) / 255.0
    r = float(region[..., 2].mean()) / 255.0
    hue, sat, val = colorsys.rgb_to_hsv(r, g, b)
    return classify_hsv(hue * 360.0, sat, val)


# --- the recogniser interface -------------------------------------------------

class Recognizer:
    """Interface: :meth:`read` returns the StationId now seen, or ``None``."""

    def read(self) -> Optional[StationId]:
        raise NotImplementedError


class _CameraRecognizerBase(Recognizer):
    """Shared capture plumbing: open the MJPG stream once, remember if it's dead.

    ``read()`` grabs a handful of frames and lets the subclass classify them. If
    cv2 or the stream is unavailable the recogniser goes permanently silent
    (returns None) instead of blocking every arrival -- the Dispatcher then just
    trusts the feature count, exactly as before recognition existed.
    """

    FRAMES_PER_READ = 5

    def __init__(self, cam_url: Optional[str] = None) -> None:
        self._url = cam_url if cam_url is not None else config.CAM_URL
        self._cv2: Any = None
        self._cap: Any = None
        self._dead = False

    def _ensure_open(self) -> bool:
        if self._dead:
            return False
        if self._cap is not None:
            return True
        try:
            import cv2  # type: ignore
        except Exception:
            self._dead = True
            return False
        cap = cv2.VideoCapture(self._url)
        if not cap.isOpened():
            cap.release()
            self._dead = True                # don't retry (and block) every stop
            return False
        self._cv2, self._cap = cv2, cap
        for _ in range(3):                   # flush stale buffered frames
            cap.read()
        return True

    def release(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def read(self) -> Optional[StationId]:
        if not self._ensure_open():
            return None
        votes = {}
        for _ in range(self.FRAMES_PER_READ):
            ok, frame = self._cap.read()
            if not ok or frame is None:
                continue
            st = self._classify(frame)
            if st is not None:
                votes[st] = votes.get(st, 0) + 1
        if not votes:
            return None
        return max(votes, key=lambda s: votes[s])   # majority over the burst

    def _classify(self, frame: Any) -> Optional[StationId]:  # pragma: no cover
        raise NotImplementedError


class CameraColorRecognizer(_CameraRecognizerBase):
    """Recognise the coloured card at a station from the live camera."""

    def _classify(self, frame: Any) -> Optional[StationId]:
        return classify_bgr_frame(frame)


class ArucoRecognizer(_CameraRecognizerBase):
    """Recognise a printed ArUco marker (DICT_4X4_50) at a station.

    Print the IDs in :data:`STATION_ARUCO_ID` (one per room). Needs
    ``opencv-contrib`` on the Pi for ``cv2.aruco``.
    """

    def _classify(self, frame: Any) -> Optional[StationId]:
        cv2 = self._cv2
        try:
            aruco = cv2.aruco
            detector_dict = aruco.getPredefinedDictionary(aruco.DICT_4X4_50)
        except AttributeError:               # cv2 built without contrib
            self._dead = True
            return None
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        corners, ids, _rej = aruco.detectMarkers(gray, detector_dict)
        if ids is None or len(ids) == 0:
            return None
        seen = int(ids.flatten()[0])
        for st, marker_id in STATION_ARUCO_ID.items():
            if marker_id == seen:
                return st
        return None
