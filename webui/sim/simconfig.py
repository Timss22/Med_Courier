"""A sim-specific tuning config.

The mission and its turn primitives all take a ``cfg`` object (defaulting to
``hospital.config``). The design doc is explicit that the turn timings are
*track-specific tuning*: "tune UP if it stops sideways, DOWN if it overshoots."

The virtual track's intersection geometry wants a bigger blind kick than the
physical defaults, so the spin clears the hub patch before it starts hunting the
crossing arm (otherwise the seek re-locks on the hub and the robot leaves on the
wrong arm). We copy every value from the real config and override ONLY the two
blind-kick durations -- the follower, duties, thresholds and route stay hers.
"""
from __future__ import annotations

import types

from hospital import config as _config


def make_config(**overrides) -> types.SimpleNamespace:
    ns = types.SimpleNamespace()
    for name in dir(_config):
        if not name.startswith("_"):
            setattr(ns, name, getattr(_config, name))
    # sim-track turn tuning (only the blind kicks change)
    ns.TURN_KICK = 0.55          # ~40 deg blind spin -> clears the hub before seeking
    ns.TURN_AROUND_KICK = 1.05   # ~75 deg blind spin for the 180 before seeking
    for k, v in overrides.items():
        setattr(ns, k, v)
    return ns
