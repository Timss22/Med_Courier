"""The virtual world: a fake robot on a fake plus-shaped track.

This module lets your sister's REAL mission code run on a PC with no robot. It
works by impersonating the two things the mission talks to the physical world
through:

  * ``SimGpio`` -- a stand-in for the Raspberry Pi's GPIO pins. When the mission
    sets a motor direction pin or reads a line-sensor pin, it is really talking to
    this object. Nothing in the mission changes.
  * ``SimWorld`` -- the physics. It knows where the robot is on the track (its
    pose: x, y, heading), turns motor commands into movement, and answers "what
    does each line sensor see right now?" from that pose.

The trick that ties them together is TIME. The mission drives in little pulses:
"go forward for 0.10 s, brake, wait 0.12 s, look again." We hand the mission a
custom ``sleep`` function; every time it "sleeps", we advance the physics by that
much using whatever the motors are currently set to. So the mission's own
closed-loop control actually steers a virtual robot -- it is a real simulation,
not a scripted animation.

Coordinate system (top-down): +x = East, +y = North, angle 0 = facing East,
angle +90 deg = facing North. All distances are in centimetres.
"""
from __future__ import annotations

import math
import random
from typing import Dict, Optional, Tuple

from hospital import config

# --- track geometry (the plus/cross) ----------------------------------------
ARM = 40.0            # length of each arm, hub -> station (cm)
R_HUB = 3.2           # radius of the black patch at the central hub (reads all-black)
STATION_DEPTH = 3.5   # how far the station box reaches back along its arm
STATION_HALF = 2.0    # half-width of the station box (across the arm)
TAPE_HALF = 1.0       # half-width of the thin black tape on the arms

# The four stations, by compass point (per the user's layout). Each has a
# position, a one-letter map label, and a COLOUR -- the colour is unused today but
# is what Phase D's recognize_station() will read to know where it is.
STATIONS: Dict[str, Dict] = {
    "DOCK":     {"pos": (-ARM, 0.0), "label": "D", "color": "cyan"},    # West  (charging/home)
    "PHARMACY": {"pos": (0.0, -ARM), "label": "P", "color": "blue"},    # South
    "ROOMB":    {"pos": (ARM, 0.0),  "label": "B", "color": "green"},   # East
    "ROOMA":    {"pos": (0.0, ARM),  "label": "A", "color": "yellow"},  # North (decorative)
}
HUB = (0.0, 0.0)


def _inner_edge(pos):
    """Point where a station box meets its arm (STATION_DEPTH back toward the hub)."""
    sx, sy = pos
    if sy == 0:
        return (sx - (STATION_DEPTH if sx > 0 else -STATION_DEPTH), 0.0)
    return (0.0, sy - (STATION_DEPTH if sy > 0 else -STATION_DEPTH))


def _station_box(pos):
    """Axis-aligned black box at a dead-end, from the arm's inner edge out to the
    dead-end. Its far edge (away from the hub) is flat, so once the sensor bar
    creeps past the dead-end every channel goes white at once -> a clean STATION.
    """
    sx, sy = pos
    ix, iy = _inner_edge(pos)
    if sy == 0:
        return (min(sx, ix), max(sx, ix), -STATION_HALF, STATION_HALF)
    return (-STATION_HALF, STATION_HALF, min(sy, iy), max(sy, iy))


_STATION_BOXES = [_station_box(st["pos"]) for st in STATIONS.values()]
# thin tape stops at the box's inner edge, so the tape's rounded end never bleeds
# black past the dead-end (which would masquerade as a junction).
_TAPE_ENDS = [_inner_edge(st["pos"]) for st in STATIONS.values()]

# --- sensor bar geometry -----------------------------------------------------
# The four IR sensors sit in a row across the front of the robot. FRONT_OFFSET is
# how far ahead of the robot's centre the bar is; SENSOR_LAT is each sensor's
# sideways position (left is +, matching the tracker order L1 L2 R1 R2).
FRONT_OFFSET = 5.0
SENSOR_LAT: Tuple[Tuple[str, float], ...] = (
    ("L1", 1.5), ("L2", 0.5), ("R1", -0.5), ("R2", -1.5),
)

# --- drive model -------------------------------------------------------------
SPEED_SCALE = 0.55    # cm/s of wheel speed per 1% of PWM duty
WHEELBASE = 28.0      # virtual track width. Bigger = gentler spins, so a spin pulse
                      # rotates only a few degrees -- fine enough for the follower to
                      # catch the centred window, yet still completes 90/180 turns
                      # inside the seek time budget. (Too small = it skips over centre
                      # and spins in place forever; that was the first-cut bug.)
CLOCK_TICK = 0.01     # sim-seconds added each time the mission reads the clock
                      # (keeps time moving even on loop steps that don't "sleep")

# --- obstacle ----------------------------------------------------------------
OBST_RANGE = 60.0       # how far ahead the ultrasonic "sees" (cm)
OBST_LAT_TOL = 7.0      # obstacle counts as "in the way" only if within this side gap
OBST_CLEAR_AFTER = 2.5  # sim-seconds after first blocking, the "person" walks away

_TRACK_PINS = {
    config.TRACK_L1: "L1", config.TRACK_L2: "L2",
    config.TRACK_R1: "R1", config.TRACK_R2: "R2",
}


def _dist_point_segment(px, py, ax, ay, bx, by) -> float:
    """Shortest distance from point (px,py) to the line segment A-B."""
    vx, vy = bx - ax, by - ay
    wx, wy = px - ax, py - ay
    seg_len2 = vx * vx + vy * vy
    t = 0.0 if seg_len2 == 0 else (wx * vx + wy * vy) / seg_len2
    t = max(0.0, min(1.0, t))
    cx, cy = ax + t * vx, ay + t * vy
    return math.hypot(px - cx, py - cy)


class _Pwm:
    """Stand-in for RPi.GPIO PWM: just remembers the last duty cycle set."""

    def __init__(self) -> None:
        self.duty = 0.0

    def start(self, duty: float) -> None:
        self.duty = duty

    def ChangeDutyCycle(self, duty: float) -> None:  # noqa: N802 (match RPi.GPIO)
        self.duty = duty

    def ChangeFrequency(self, freq: float) -> None:  # noqa: N802
        pass

    def stop(self) -> None:
        self.duty = 0.0


class SimGpio:
    """Fake GPIO. The mission thinks it is toggling real pins; it is talking here.

    Output pins (motor direction, LED) are stored in ``self.out``. PWM channels
    (motor speed) are stored in ``self.pwm``. Reading an input pin for a line
    sensor asks the world what that sensor sees from the robot's current pose.
    """

    BCM = "BCM"
    OUT = "OUT"
    IN = "IN"
    HIGH = 1
    LOW = 0

    def __init__(self, world: "SimWorld") -> None:
        self.world = world
        self.out: Dict[int, int] = {}
        self.pwm: Dict[int, _Pwm] = {}

    # -- RPi.GPIO surface the mission uses --
    def setmode(self, mode) -> None: pass
    def setwarnings(self, flag) -> None: pass

    def setup(self, pin, direction, initial: int = LOW) -> None:
        if direction == self.OUT:
            self.out[pin] = initial

    def output(self, pin, value) -> None:
        self.out[pin] = int(value)

    def input(self, pin) -> int:
        if pin in _TRACK_PINS:
            return self.world.sensor_bit(_TRACK_PINS[pin])
        return self.HIGH  # any other input (e.g. echo/button) reads idle-high

    def PWM(self, pin, freq) -> _Pwm:  # noqa: N802
        p = _Pwm()
        self.pwm[pin] = p
        return p

    def cleanup(self) -> None:
        pass

    # -- helpers the world reads --
    def _dir(self, pin_a, pin_b) -> int:
        """Decode one wheel's direction from its two direction pins: +1/-1/0."""
        a, b = self.out.get(pin_a, 0), self.out.get(pin_b, 0)
        if a and not b:
            return 1
        if b and not a:
            return -1
        return 0

    def _duty(self, en_pin) -> float:
        p = self.pwm.get(en_pin)
        return p.duty if p is not None else 0.0


class SimWorld:
    """Holds the robot's pose and the track, and advances the physics over time."""

    def __init__(self, seed: Optional[int] = None, with_obstacle: bool = True) -> None:
        self.rng = random.Random(seed)
        # start ON the dock box, facing the hub (East) -- matches the real mission,
        # which begins already facing out of the charging station.
        sx, sy = STATIONS["DOCK"]["pos"]
        self.x, self.y, self.th = sx, sy, 0.0
        self.t = 0.0
        self.gpio: SimGpio = None  # set by Sim after construction
        # obstacle bookkeeping
        self.obstacle: Optional[Tuple[float, float]] = None
        self.obst_blocked_at: Optional[float] = None
        if with_obstacle:
            self._spawn_obstacle()

    # -- track queries --
    def is_black(self, px: float, py: float) -> bool:
        """True if the floor at world point (px,py) is black (tape/hub/station)."""
        if math.hypot(px, py) <= R_HUB:
            return True
        for xmin, xmax, ymin, ymax in _STATION_BOXES:
            if xmin <= px <= xmax and ymin <= py <= ymax:
                return True
        for ex, ey in _TAPE_ENDS:
            if _dist_point_segment(px, py, HUB[0], HUB[1], ex, ey) <= TAPE_HALF:
                return True
        return False

    def _station_zone(self) -> Optional[str]:
        """Classify the sensor bar's centre against the station boxes:

          'black'  -> centre is inside a station box (report a clean all-black)
          'white'  -> centre is past a dead-end into the white beyond it
          None     -> not near a dead-end; use the real per-sensor geometry.

        Reporting the whole box as all-black and everything past it as all-white
        removes the thin partial band at a box edge that a tilted arrival would
        otherwise read as a junction. Arms and the hub are untouched, so line
        following and the turn seek still use true geometry.
        """
        bcx = self.x + math.cos(self.th) * FRONT_OFFSET
        bcy = self.y + math.sin(self.th) * FRONT_OFFSET
        for st in STATIONS.values():
            sx, sy = st["pos"]
            if sy == 0:                                   # E/W dead-end
                if abs(bcy) >= STATION_HALF:
                    continue
                sign = 1 if sx > 0 else -1
                inner = sx - sign * STATION_DEPTH
                lo, hi = min(inner, sx), max(inner, sx)
                if lo <= bcx <= hi:
                    return "black"
                if (bcx - sx) * sign > 0:
                    return "white"
            else:                                         # N/S dead-end
                if abs(bcx) >= STATION_HALF:
                    continue
                sign = 1 if sy > 0 else -1
                inner = sy - sign * STATION_DEPTH
                lo, hi = min(inner, sy), max(inner, sy)
                if lo <= bcy <= hi:
                    return "black"
                if (bcy - sy) * sign > 0:
                    return "white"
        return None

    def sensor_bit(self, name: str) -> int:
        """What one named sensor reads: 0 = black tape, 1 = white floor."""
        zone = self._station_zone()
        if zone == "black":
            return 0
        if zone == "white":
            return 1
        lat = dict(SENSOR_LAT)[name]
        # sensor world position = robot centre + forward*FRONT_OFFSET + left*lat
        hx, hy = math.cos(self.th), math.sin(self.th)     # heading (forward) unit
        lx, ly = -math.sin(self.th), math.cos(self.th)    # left unit (90 deg CCW)
        px = self.x + hx * FRONT_OFFSET + lx * lat
        py = self.y + hy * FRONT_OFFSET + ly * lat
        return 0 if self.is_black(px, py) else 1

    # -- physics --
    def _integrate(self, dt: float) -> None:
        """Advance the pose for dt seconds using the current motor settings."""
        g = self.gpio
        if g is None:
            return
        left_dir = g._dir(config.IN1, config.IN2)
        right_dir = g._dir(config.IN3, config.IN4)
        vL = left_dir * g._duty(config.ENA) * SPEED_SCALE
        vR = right_dir * g._duty(config.ENB) * SPEED_SCALE
        if vL == 0 and vR == 0:
            return
        # differential-drive kinematics, done in small sub-steps for accuracy
        steps = max(1, int(dt / 0.02))
        ddt = dt / steps
        for _ in range(steps):
            v = (vL + vR) / 2.0                 # forward speed
            omega = (vR - vL) / WHEELBASE       # turn rate
            self.th += omega * ddt
            self.x += v * math.cos(self.th) * ddt
            self.y += v * math.sin(self.th) * ddt

    # -- the time hooks handed to the mission --
    def sleep(self, dt: float) -> None:
        """Mission's ``sleep``: move the world forward by dt using the motors."""
        if dt > 0:
            self._integrate(dt)
            self.t += dt

    def clock(self) -> float:
        """Mission's ``clock``: read the sim time (nudged so time never stalls)."""
        self.t += CLOCK_TICK
        return self.t

    # -- obstacle --
    def _spawn_obstacle(self) -> None:
        """Drop an obstacle partway along one of the three legs the robot drives."""
        directions = [STATIONS[n]["pos"] for n in ("DOCK", "PHARMACY", "ROOMB")]
        sx, sy = self.rng.choice(directions)
        frac = self.rng.uniform(0.4, 0.7)
        self.obstacle = (sx * frac, sy * frac)

    def measure(self, **_kw) -> float:
        """Ultrasonic stand-in: cm to an obstacle ahead, or -1 if the way is clear.

        Injected in place of ``Ultrasonic.measure`` (exactly as the unit tests do),
        so the mission's obstacle safety layer runs for real against the sim.
        """
        if self.obstacle is None:
            return -1.0
        if self.obst_blocked_at is not None and self.t - self.obst_blocked_at > OBST_CLEAR_AFTER:
            return -1.0  # the "person" has moved on -> clear
        ox, oy = self.obstacle
        dx, dy = ox - self.x, oy - self.y
        hx, hy = math.cos(self.th), math.sin(self.th)
        ahead = dx * hx + dy * hy                 # distance component straight ahead
        lateral = abs(-dx * hy + dy * hx)         # side offset from our heading line
        if 0 < ahead < OBST_RANGE and lateral < OBST_LAT_TOL:
            if self.obst_blocked_at is None and ahead < config.US_STOP_CM + 5:
                self.obst_blocked_at = self.t    # start the "walks away" timer
            return ahead
        return -1.0

    def current_station(self):
        """Which station the robot is physically parked at (its name), or None.

        The sim's stand-in for a camera reading a colour/marker: when the robot is
        stopped at a dead-end it is within a few cm of that station, so we report
        it; out in a corridor it returns None (nothing to recognise there).
        """
        best, best_d = None, 1e9
        for name, st in STATIONS.items():
            sx, sy = st["pos"]
            d = math.hypot(self.x - sx, self.y - sy)
            if d < best_d:
                best, best_d = name, d
        return best if best_d < 12.0 else None

    def dock_at(self, name: str) -> None:
        """Snap the pose to the station's exact parked pose (facing the dead-end).

        Models what a marker gives you in the real world: reading the ArUco tag
        yields the robot's precise position/angle relative to the station, so it
        can re-localise ("dock"). Without wheel encoders, tiny pose errors compound
        over many legs; re-docking at each recognised station wipes that drift --
        which is exactly why markers make a big, multi-trip hospital robot reliable.
        """
        sx, sy = STATIONS[name]["pos"]
        self.x, self.y = sx, sy
        self.th = math.atan2(sy, sx)          # heading = outward = facing the dead-end


class Sim:
    """Bundles a world + its fake GPIO and exposes the hooks the mission needs."""

    def __init__(self, seed: Optional[int] = None, with_obstacle: bool = True) -> None:
        self.world = SimWorld(seed=seed, with_obstacle=with_obstacle)
        self.gpio = SimGpio(self.world)
        self.world.gpio = self.gpio
        self.on_render = None          # optional callback(world) for live frames
        self._last_render = 0.0
        self._render_every = 1.2       # sim-seconds between live frames

    def sleep(self, dt: float) -> None:
        self.world.sleep(dt)
        if self.on_render is not None and self.world.t - self._last_render >= self._render_every:
            self._last_render = self.world.t
            self.on_render(self.world)

    def clock(self) -> float:
        return self.world.clock()
