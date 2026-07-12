"""Unit tests for the dispatch job board and menu (pure file logic, runs anywhere)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from hospital.jobs import CHARGE, JOB_MENU, JobBoard
from hospital.control.route_map import validate_itinerary
from hospital.perception.recognition import StationId


class JobBoardTest(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        os.unlink(self.path)                 # start with no file, like a fresh boot

    def tearDown(self):
        for p in (self.path, self.path + ".tmp"):
            try:
                os.unlink(p)
            except OSError:
                pass

    def test_post_then_poll_roundtrip(self):
        consumer = JobBoard(self.path)       # dispatcher starts first
        producer = JobBoard(self.path)       # server handles a request
        producer.post("job", "2")
        cmd = consumer.poll(("job",))
        self.assertIsNotNone(cmd)
        self.assertEqual(cmd["value"], "2")
        self.assertIsNone(consumer.poll(("job",)))     # consumed: no double-take

    def test_stale_commands_before_start_are_ignored(self):
        JobBoard(self.path).post("job", "1")           # pressed before launch
        consumer = JobBoard(self.path)                 # dispatcher boots after
        self.assertIsNone(consumer.poll(("job",)))

    def test_new_command_replaces_old_single_slot(self):
        consumer = JobBoard(self.path)
        producer = JobBoard(self.path)
        producer.post("job", "1")
        producer.post("job", "4")                      # operator changed their mind
        cmd = consumer.poll(("job",))
        self.assertEqual(cmd["value"], "4")            # only the latest survives

    def test_kind_filter_does_not_consume_other_kinds(self):
        consumer = JobBoard(self.path)
        JobBoard(self.path).post("confirm")
        self.assertIsNone(consumer.poll(("job",)))     # not a job...
        self.assertIsNotNone(consumer.poll(("confirm",)))  # ...still there for confirm

    def test_corrupt_or_missing_file_is_safe(self):
        consumer = JobBoard(self.path)
        self.assertIsNone(consumer.poll(("job",)))     # no file yet
        with open(self.path, "w") as f:
            f.write("{not json")
        self.assertIsNone(consumer.poll(("job",)))     # corrupt = no command


class JobMenuTest(unittest.TestCase):
    def test_menu_has_the_four_specified_options(self):
        self.assertEqual(len(JOB_MENU), 4)
        rooms = [it[0] for _, it in JOB_MENU]
        self.assertEqual(rooms, [StationId.ROOMA, StationId.ROOMB,
                                 StationId.ROOMA, StationId.ROOMB])

    def test_every_menu_itinerary_obeys_no_room_to_room(self):
        for _, itinerary in JOB_MENU:
            # jobs are chosen at the pharmacy, so validate from there
            validate_itinerary([StationId.PHARMACY] + list(itinerary))

    def test_room_to_room_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_itinerary([StationId.ROOMA, StationId.ROOMB])

    def test_charge_sentinel_distinct_from_menu_slots(self):
        self.assertNotIn(CHARGE, ("1", "2", "3", "4"))


if __name__ == "__main__":
    unittest.main()
