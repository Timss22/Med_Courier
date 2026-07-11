"""Run the delivery mission inside the simulator and render it live.

    python sim/run.py            # random obstacle
    python sim/run.py --seed 1   # reproducible run
    python sim/run.py --no-obstacle

This wires the sim's fake hardware into the real ``Mission`` and starts it. The
only "injections" are the ones the project's own tests already use: a fake GPIO,
and a sim ``ultrasonic.measure`` / ``camera``. No mission code is changed.
"""
from __future__ import annotations

import argparse
import os
import sys

# make `import hospital` and `from sim...` work no matter where we're launched
_WEBUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _WEBUI not in sys.path:
    sys.path.insert(0, _WEBUI)

import numpy as np

from hospital.mission import Mission
from sim.render import render
from sim.simconfig import make_config
from sim.world import Sim

_MILESTONES = ("STARTED", "LEG ", "FEATURE", "OBSTACLE", "PATH_CLEAR",
               "LOAD_MEDICINE", "MEDICINE_LOADED", "VERIFY", "PICKUP",
               "MISSION_COMPLETE", "TIME_CAP", "ERROR")


class FakeCamera:
    """Camera stand-in that scripts a 'hand reaches in, then settles' pickup.

    Returns small grayscale frames. The mission's motion detector sees a spike
    (the reach) followed by stillness (the settle) and confirms the delivery --
    demonstrating the real perception path with no webcam.
    """

    def __init__(self) -> None:
        still = np.full((120, 160), 100, dtype=np.uint8)
        hand = still.copy()
        hand[30:90, 40:120] = 220           # a bright blob = a hand in frame
        self._frames = [still, still, hand, hand, still, still]
        self._i = 0

    def open(self) -> bool:
        return True

    def read_gray(self):
        f = self._frames[min(self._i, len(self._frames) - 1)]
        self._i += 1
        return f

    def release(self) -> None:
        pass


def main() -> int:
    ap = argparse.ArgumentParser(description="Hospital robot PC simulator")
    ap.add_argument("--seed", type=int, default=None, help="reproducible obstacle placement")
    ap.add_argument("--no-obstacle", action="store_true", help="run with a clear path")
    ap.add_argument("--quiet-frames", action="store_true", help="only draw at milestones")
    args = ap.parse_args()

    sim = Sim(seed=args.seed, with_obstacle=not args.no_obstacle)

    def log(msg: str) -> None:
        print("[t=%6.2f] %s" % (sim.world.t, msg))
        if any(msg.startswith(k) for k in _MILESTONES):
            print(render(sim.world))

    if not args.quiet_frames:
        sim.on_render = lambda w: print(render(w))   # smooth live frames while driving

    # Build the REAL mission, handing it the sim's hardware + time + track tuning.
    mission = Mission(gpio=sim.gpio, cfg=make_config(), sleep=sim.sleep,
                      clock=sim.clock, log=log)
    # Inject the sim ultrasonic + camera (same pattern the unit tests use).
    mission.us.measure = sim.world.measure
    mission.camera = FakeCamera()

    print("=== Smart Hospital Delivery -- PC simulation ===")
    if sim.world.obstacle is not None:
        print("obstacle placed at (%+.0f, %+.0f)" % sim.world.obstacle)
    print(render(sim.world))

    final = mission.run()

    print("\n=== FINISHED in state: %s  (sim time %.1fs) ===" % (final.name, sim.world.t))
    return 0 if final.name == "MISSION_COMPLETE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
