"""The "map inside the Pi": the corridor network as a graph + a route planner.

Instead of hand-writing a turn list for every possible trip, the robot stores the
network and COMPUTES the turns for any start -> destination. For the plus track the
network is one hub with four dead-end rooms, each on a compass bearing from the
hub. A trip is always: leave the current dead-end (a 180 if we are facing in),
drive to the hub, take the exit whose bearing matches the destination, and stop at
the destination dead-end.

The exit turn is derived from bearings, so it works for ANY pair of rooms and
scales to a bigger hospital by adding nodes/edges -- the planner does not change.
This reproduces the hand-tuned ``navigation.ROUTE`` exactly (dock->pharmacy=right,
pharmacy->roomB=right, roomB->dock=straight), but for every route, not just three.
"""
from __future__ import annotations

from typing import List, Sequence

from ..perception.recognition import StationId
from .navigation import Action

# Bearing from the hub OUT to each station, in degrees (E=0, N=90, W=180, S=270).
# Matches the physical layout: dock=West, pharmacy=South, Room B=East, Room A=North.
HUB_BEARING = {
    StationId.ROOMB: 0,
    StationId.ROOMA: 90,
    StationId.DOCK: 180,
    StationId.PHARMACY: 270,
}

ROOMS = {StationId.ROOMA, StationId.ROOMB}


def _turn_at_hub(src: StationId, dst: StationId) -> Action:
    """Which way to turn at the hub when arriving from ``src`` and leaving to ``dst``."""
    heading_in = (HUB_BEARING[src] + 180) % 360     # we arrive heading FROM src toward hub
    delta = (HUB_BEARING[dst] - heading_in) % 360   # rotation needed to face dst
    if delta == 0:
        return Action.GO_STRAIGHT                    # opposite arms: straight through
    if delta == 90:
        return Action.TURN_LEFT
    if delta == 270:
        return Action.TURN_RIGHT
    raise ValueError("no single-hub move %s -> %s (delta=%d)" % (src, dst, delta))


def plan_leg(src: StationId, dst: StationId) -> List[Action]:
    """The action at each feature for a trip src -> dst: ``[hub turn, STOP]``.

    (Whether the leg must begin with a 180 turn-around -- because the robot is
    sitting at a dead-end facing in -- is decided by the caller, which knows the
    robot's current facing.)
    """
    if src == dst:
        raise ValueError("already at %s" % dst.value)
    return [_turn_at_hub(src, dst), Action.STOP]


def validate_itinerary(stops: Sequence[StationId]) -> None:
    """Enforce the house rule: never hop room -> room; route via pharmacy/charging."""
    for a, b in zip(stops, stops[1:]):
        if a in ROOMS and b in ROOMS:
            raise ValueError("room->room trip is not allowed: %s -> %s"
                             % (a.value, b.value))
