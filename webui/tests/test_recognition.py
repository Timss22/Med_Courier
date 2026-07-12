"""Unit tests for station recognition's pure classification logic.

No cv2 and no camera: the hue/frame classifiers are pure numpy/colorsys, so the
exact code the Pi will run on real frames is verified here with synthetic ones.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np

from hospital.perception.recognition import (
    STATION_ARUCO_ID, STATION_COLOR, StationId,
    classify_bgr_frame, classify_hsv)


def card(b, g, r, h=60, w=80):
    """A synthetic BGR frame filled with one colour (like a card filling the view)."""
    frame = np.zeros((h, w, 3), dtype=np.uint8)
    frame[..., 0], frame[..., 1], frame[..., 2] = b, g, r
    return frame


class ClassifyHsvTest(unittest.TestCase):
    def test_reference_hues_map_to_their_stations(self):
        self.assertIs(classify_hsv(240, 1.0, 1.0), StationId.PHARMACY)  # blue
        self.assertIs(classify_hsv(120, 1.0, 1.0), StationId.ROOMB)     # green
        self.assertIs(classify_hsv(60, 1.0, 1.0), StationId.ROOMA)      # yellow
        self.assertIs(classify_hsv(180, 1.0, 1.0), StationId.DOCK)      # cyan

    def test_unsaturated_floor_is_rejected(self):
        self.assertIsNone(classify_hsv(240, 0.1, 0.9))   # washed-out grey/white
        self.assertIsNone(classify_hsv(240, 0.9, 0.05))  # too dark

    def test_off_palette_hue_is_rejected(self):
        self.assertIsNone(classify_hsv(0, 1.0, 1.0))     # pure red: not a card

    def test_lighting_shift_within_tolerance_still_matches(self):
        self.assertIs(classify_hsv(240 + 25, 0.8, 0.6), StationId.PHARMACY)


class ClassifyFrameTest(unittest.TestCase):
    def test_solid_cards_classify(self):
        self.assertIs(classify_bgr_frame(card(255, 0, 0)), StationId.PHARMACY)
        self.assertIs(classify_bgr_frame(card(0, 255, 0)), StationId.ROOMB)
        self.assertIs(classify_bgr_frame(card(0, 255, 255)), StationId.ROOMA)
        self.assertIs(classify_bgr_frame(card(255, 255, 0)), StationId.DOCK)

    def test_grey_scene_returns_none(self):
        self.assertIsNone(classify_bgr_frame(card(128, 128, 128)))

    def test_centre_patch_ignores_background(self):
        # grey floor everywhere, a green card only in the middle quarter
        frame = card(128, 128, 128)
        frame[15:45, 20:60] = (0, 255, 0)
        self.assertIs(classify_bgr_frame(frame), StationId.ROOMB)

    def test_tiny_frame_does_not_crash(self):
        self.assertIs(classify_bgr_frame(card(255, 0, 0, h=2, w=2)),
                      StationId.PHARMACY)


class TablesTest(unittest.TestCase):
    def test_every_station_has_a_colour_and_a_marker_id(self):
        for st in StationId:
            self.assertIn(st, STATION_COLOR)
            self.assertIn(st, STATION_ARUCO_ID)

    def test_marker_ids_are_unique(self):
        ids = list(STATION_ARUCO_ID.values())
        self.assertEqual(len(ids), len(set(ids)))


if __name__ == "__main__":
    unittest.main()
