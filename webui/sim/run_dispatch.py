"""Run the DISPATCHER in the simulator: pick jobs, route dynamically, recognise.

    python sim/run_dispatch.py                 # scripted rush-hour demo
    python sim/run_dispatch.py --interactive   # you pick jobs from the menu

Shows the flexible robot: it goes to load at the pharmacy, then an operator picks
a job (the WebUI menu, here on the console), the robot ROUTES there itself,
RECOGNISES each stop, waits for the patient's "received medication" button, and
shuttles pharmacy<->rooms until sent to charge. The room->room rule is enforced.
"""
from __future__ import annotations

import argparse
import os
import sys

_WEBUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _WEBUI not in sys.path:
    sys.path.insert(0, _WEBUI)

from hospital.dispatch import Dispatcher
from hospital.perception.recognition import StationId
from sim.recognizer import SimRecognizer
from sim.render import render
from sim.simconfig import make_config
from sim.world import Sim

# The pharmacy dispatch menu -- exactly the four options you specified. Each is
# [room, end]; none is room->room, so the house rule holds by construction.
MENU = [
    ("Room A, then charging",         [StationId.ROOMA, StationId.DOCK]),
    ("Room B, then charging",         [StationId.ROOMB, StationId.DOCK]),
    ("Room A, then back to pharmacy", [StationId.ROOMA, StationId.PHARMACY]),
    ("Room B, then back to pharmacy", [StationId.ROOMB, StationId.PHARMACY]),
]


class JobMenu:
    """The 'WebUI' the operator uses at the pharmacy to pick the next job."""

    def __init__(self, script=None):
        self._script = list(script) if script else None
        self._i = 0

    def __call__(self):
        print("\n  == PHARMACY DISPATCH (choose a job) ==")
        for k, (label, _) in enumerate(MENU, 1):
            print("    %d) %s" % (k, label))
        if self._script is not None:
            if self._i >= len(self._script):
                print("    > (demo finished -> return to charging)")
                return None
            choice = self._script[self._i]
            self._i += 1
            print("    > demo picks: %d" % choice)
        else:
            raw = input("    choose 1-4 (or q to charge & quit): ").strip().lower()
            if not raw or raw.startswith("q"):
                return None
            choice = int(raw)
        label, itinerary = MENU[choice - 1]
        print("    DISPATCHING: %s" % label)
        return itinerary


class SimPatient:
    """The room's 'received medication' button. Auto-presses after a short wait."""

    def __init__(self, presses_after=4):
        self._n = 0
        self._k = presses_after

    def __call__(self, _station):
        self._n += 1
        if self._n >= self._k:
            self._n = 0
            return True
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description="Hospital dispatcher simulation")
    ap.add_argument("--interactive", action="store_true", help="pick jobs yourself")
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()

    sim = Sim(seed=args.seed, with_obstacle=False)   # focus on routing/recognition

    def log(msg):
        print("[t=%6.2f] %s" % (sim.world.t, msg))
        if "RECOGNISED" in msg or "DOCKED" in msg:
            print(render(sim.world))

    # scripted rush-hour: B then pharmacy, A then pharmacy, A then charging
    script = None if args.interactive else [4, 3, 1]
    dispatcher = Dispatcher(
        gpio=sim.gpio,
        cfg=make_config(),
        recognizer=SimRecognizer(sim.world),
        choose_job=JobMenu(script),
        patient_confirm=SimPatient(),
        sleep=sim.sleep,
        clock=sim.clock,
        log=log,
    )
    dispatcher.us.measure = sim.world.measure    # sim ultrasonic (clear path here)

    print("=== Smart Hospital Delivery -- DISPATCHER simulation ===")
    print(render(sim.world))
    dispatcher.run()
    print("\n=== dispatcher finished (sim time %.1fs) ===" % sim.world.t)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
