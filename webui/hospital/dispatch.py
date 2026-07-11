"""Dispatcher: send the robot on multi-stop itineraries, recognising each stop.

This is the flexible successor to the fixed mission FSM. Instead of a hard-wired
dock -> pharmacy -> Room B -> home, it drives an ITINERARY (an ordered list of
:class:`StationId`), planning each leg from the map (``route_map.plan_leg``) and
following the tape with the SAME proven primitives your sister wrote: the
weighted-position line follower, feature counting, closed-loop turns, and the
ultrasonic stop-and-wait obstacle layer. On arrival it RECOGNISES the station as a
ground-truth check.

Everything a demo or WebUI needs is injected, so the logic is identical on the Pi
and in the simulator:
  * ``recognizer.read()``   -> which station the camera sees (colour/ArUco / sim)
  * ``choose_job()``        -> the next itinerary the operator picked (WebUI menu)
  * ``patient_confirm(id)`` -> the "received medication" button at a room

House rule enforced by :func:`route_map.validate_itinerary`: no room -> room hop;
every trip is anchored through the pharmacy or charging dock.
"""
from __future__ import annotations

import time
from typing import Any, Callable, List, Optional

from . import config
from .control.line_follow import Drive, LineFollower
from .control.navigation import Action, Navigator, turn, turn_around
from .control.route_map import ROOMS, plan_leg, validate_itinerary
from .hardware.backend import get_gpio
from .hardware.buzzer import Buzzer
from .hardware.led import StatusLed
from .hardware.line_sensor import LineSensor
from .hardware.motors import Motors
from .hardware.ultrasonic import ObstacleMonitor, Ultrasonic
from .perception.intersection import advance_off_black, classify_feature
from .perception.recognition import Recognizer, StationId
from .perception.stop_box import StopBoxDetector


class NavigationError(Exception):
    """Raised when a leg cannot be trusted (miscount / lost line / missed turn)."""


def _default_choose_job() -> Optional[List[StationId]]:
    return None


def _always_confirm(_station: StationId) -> bool:
    return True


class Dispatcher:
    """Runs itineraries over the taped network, reusing the mission primitives."""

    def __init__(
        self,
        gpio: Any = None,
        cfg: Any = config,
        recognizer: Optional[Recognizer] = None,
        choose_job: Callable[[], Optional[List[StationId]]] = _default_choose_job,
        patient_confirm: Callable[[StationId], bool] = _always_confirm,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
        log: Callable[[str], None] = print,
    ) -> None:
        self.c = cfg
        self.sleep = sleep
        self.clock = clock
        self.log = log
        self.recognizer = recognizer
        self.choose_job = choose_job
        self.patient_confirm = patient_confirm
        g = gpio if gpio is not None else get_gpio()
        self.gpio = g
        # hardware (same set the Mission builds)
        self.motors = Motors(g, cfg)
        self.line = LineSensor(g, cfg)
        self.us = Ultrasonic(g, cfg)
        self.led = StatusLed(g, cfg)
        self.buzzer = Buzzer(g, cfg)
        # control / perception
        self.follower = LineFollower(self.motors, cfg, sleep)
        self.detector = StopBoxDetector(cfg.STOPBOX_DEBOUNCE, clock=clock)
        self.monitor = ObstacleMonitor(cfg, clock=clock)
        self._lost = 0

    # -- lifecycle --
    def setup(self) -> None:
        for dev in (self.motors, self.line, self.us, self.led, self.buzzer):
            dev.setup()

    def shutdown(self) -> None:
        self.motors.stop()
        self.led.off()

    # -- one leg of travel (reuses the proven driving loop) --
    def _drive_leg(self, actions: List[Action], do_turn_around: bool) -> None:
        nav = Navigator({"LEG": list(actions)})
        nav.start_leg("LEG")
        self._lost = 0
        start = self.clock()
        last_measure = 0.0
        if do_turn_around:
            turn_around(self.motors, self.line, self.c, self.sleep)
        advance_off_black(self.motors, self.line, self.c, self.sleep)  # leave the box
        self.detector.reset()
        while True:
            if self.clock() - start > self.c.MISSION_MAXSEC:
                raise NavigationError("time cap on leg")
            now = self.clock()
            if now - last_measure >= self.c.US_MEASURE_INTERVAL:
                last_measure = now
                if self.monitor.update(self.us.measure(sleep=self.sleep)):
                    self._wait_until_clear(start)               # stop-and-wait
            reading = self.line.read()
            if self.detector.update(reading):
                if self._handle_feature(nav):        # True once we STOP at the dest
                    return
            else:
                self._follow_step(reading)

    def _handle_feature(self, nav: Navigator) -> bool:
        """Act on a confirmed feature. Returns True if this was the destination stop."""
        feature = classify_feature(self.motors, self.line, self.c, self.sleep)
        action = nav.peek_action()
        if action is None or not Navigator.validate(action, feature):
            raise NavigationError(
                "miscount: saw %s but planned %s"
                % (feature.value, action.value if action else "end-of-leg"))
        nav.advance()
        if action is Action.STOP:
            self.motors.brake()
            return True
        if action in (Action.TURN_LEFT, Action.TURN_RIGHT):
            if not turn(self.motors, self.line, action, self.c, self.sleep):
                raise NavigationError("turn missed the crossing arm")
        # GO_STRAIGHT already crept past the patch; resume following
        self.detector.reset()
        return False

    def _follow_step(self, reading) -> None:
        self.led.travelling()
        cmd = self.follower.step(reading)
        if cmd.drive is Drive.LOST:
            if self.follower.recover(self.line):
                self._lost = 0
            else:
                self._lost += 1
                if self._lost >= self.c.LOST_MAX_STEPS:
                    raise NavigationError("lost the line")
        else:
            self._lost = 0

    def _wait_until_clear(self, start: float) -> None:
        self.motors.brake()
        self.led.obstacle()
        self.buzzer.obstacle(self.sleep)
        self.log("OBSTACLE -> stop and wait")
        while True:
            if self.clock() - start > self.c.MISSION_MAXSEC:
                raise NavigationError("time cap while blocked")
            if not self.monitor.update(self.us.measure(sleep=self.sleep)):
                break
            self.sleep(0.05)
        self.log("path clear -> resume")

    # -- go somewhere, confirm, and act --
    def _go(self, src: StationId, dst: StationId, facing_hub: bool) -> None:
        actions = plan_leg(src, dst)
        do_turn_around = not facing_hub
        self.log("GO %s -> %s   (turn_around=%s, plan=%s)"
                 % (src.value, dst.value, do_turn_around,
                    "/".join(a.value for a in actions)))
        self._drive_leg(actions, do_turn_around)

    def _confirm_arrival(self, expected: StationId) -> None:
        if self.recognizer is None:
            return
        seen = self.recognizer.read()
        if seen is None:
            self.log("  (no marker seen -- trusting the count: %s)" % expected.value)
            return
        if seen != expected:
            raise NavigationError(
                "recognition mismatch: counted %s but SEE %s"
                % (expected.value, seen.value))
        self.log("  RECOGNISED %s (matches the count -- confirmed)" % seen.value)

    def _serve(self, station: StationId) -> None:
        self.motors.brake()
        if station is StationId.PHARMACY:
            self.led.loading()
            self.log("  PHARMACY: loading medicine (%.1fs)..." % self.c.LOAD_SECONDS)
            self.sleep(self.c.LOAD_SECONDS)
            self.buzzer.loaded(self.sleep)
            self.log("  medicine loaded")
        elif station in ROOMS:
            self.led.waiting_pickup()
            self.log("  %s: waiting for the patient's 'received medication' button..."
                     % station.value)
            t0 = self.clock()
            while self.clock() - t0 < self.c.PICKUP_TIMEOUT:
                if self.patient_confirm(station):
                    self.buzzer.success(self.sleep)
                    self.led.success_flash(self.sleep)
                    self.log("  patient confirmed receipt")
                    return
                self.sleep(0.1)
            self.log("  no confirmation (timeout) -> leaving anyway")
        else:  # DOCK
            self.led.complete()
            self.log("  DOCKED / charging")

    # -- top-level loop --
    def run(self) -> None:
        self.sleep(self.c.ARM_DELAY)
        self.setup()
        current = StationId.DOCK
        facing_hub = True                 # pre-positioned facing the hub at the dock
        self.log("READY at %s" % current.value)
        try:
            def visit(dst: StationId) -> None:
                nonlocal current, facing_hub
                validate_itinerary([current, dst])
                self._go(current, dst, facing_hub)
                current, facing_hub = dst, False   # now parked facing the dead-end
                self._confirm_arrival(dst)
                self._serve(dst)

            visit(StationId.PHARMACY)              # first, go load
            while True:
                job = self.choose_job()            # WebUI/console picks an itinerary
                if not job:
                    break
                validate_itinerary([current] + list(job))
                for dst in job:
                    visit(dst)
                if current is StationId.DOCK:       # cycle finished at charging
                    break
            if current is not StationId.DOCK:       # always park at the dock
                visit(StationId.DOCK)
            self.log("ALL DONE -- parked at the dock")
        except NavigationError as e:
            self.motors.brake()
            self.led.error_flash(self.sleep)
            self.log("NAV ERROR (fail-loud): %s" % e)
        finally:
            self.shutdown()
