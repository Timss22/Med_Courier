# PC Simulator — Smart Hospital Delivery Robot

Run your sister's **real** mission code on a virtual plus-shaped track, with no
robot. The simulator pretends to be the car's hardware (GPIO pins, ultrasonic,
camera) and simulates the physics, so the actual `hospital/` package drives a
virtual robot around the track.

## Run it

From the `webui/` folder:

```
python sim/run.py                 # random obstacle each run
python sim/run.py --seed 7        # reproducible run (same obstacle every time)
python sim/run.py --no-obstacle   # clear path
python sim/run.py --quiet-frames  # only draw the map at milestones (less scrolly)
```

You'll watch the mission go **dock → pharmacy → Room B → home**, stopping and
waiting for the obstacle, loading medicine, and confirming the camera "pickup".
It ends in `MISSION_COMPLETE`.

The top-down map: `D` dock (West), `P` pharmacy (South), `B` Room B (East),
`A` Room A (North, decorative), `+` hub, `X` obstacle, and an arrow (`> ^ < v`)
is the robot pointing where it faces.

## How it works (the three files)

| File | Role |
|---|---|
| `world.py` | `SimGpio` (fake pins) + `SimWorld` (physics: pose, differential-drive kinematics, and "what does each line sensor see from here?"). The mission's injected `sleep` is where the physics advances. |
| `render.py` | Draws the world as a top-down ASCII map. Pure presentation. |
| `run.py` | Wires the sim into the **real** `Mission` and runs it. The only injections are the same ones the project's unit tests use: a fake GPIO, `ultrasonic.measure`, and a `camera`. |
| `simconfig.py` | A copy of `hospital/config.py` with only the two blind-kick turn timings lengthened for the virtual track's geometry — exactly the "tune per track" the design doc calls for. No mission code changes. |

Nothing in your sister's original `hospital/` files is modified — the simulator
drives them from the outside, which is the whole point of the hardware seam
(`hardware/backend.py`).

## The dispatcher (flexible multi-room delivery)

```
python sim/run_dispatch.py                # scripted rush-hour demo
python sim/run_dispatch.py --interactive  # you pick jobs from the pharmacy menu
```

This is the extended robot: it loads at the pharmacy, then an operator picks a job
from the menu (the stand-in for the WebUI), and the robot ROUTES itself to the
room, RECOGNISES the station on arrival, waits for the patient's "received
medication" button, and shuttles pharmacy<->rooms until sent to charge.

New modules it uses (added alongside your sister's code, hers untouched):

| File | Role |
|---|---|
| `hospital/perception/recognition.py` | `recognize_station()` — know where you are by *seeing* it. Colour today; one-line swap to ArUco markers for a big hospital. |
| `hospital/control/route_map.py` | The "map in the Pi": the corridor network as a graph; **computes** the turns for any room→any room (reproduces the hand-tuned routes, and generalises). |
| `hospital/dispatch.py` | The `Dispatcher`: runs multi-stop itineraries, reusing the same line-follow / feature-count / turn / obstacle primitives. Enforces the "no room→room" rule. |
| `sim/recognizer.py` | The sim's stand-in for the camera; also re-docks the robot on each read (models ArUco pose docking, which cancels drift over many legs). |
| `sim/run_dispatch.py` | The console "WebUI": the pharmacy job menu + the patient button. |

## Running the dispatcher on the REAL robot (WebUI)

The dispatcher is wired into the actual web panel too:

- `webui_dispatch.py` — the entry the framework launches (registered in
  `server.py` as the `dispatch` experiment, python3).
- `hospital/jobs.py` — the **job board**: server and robot run as separate
  processes, so browser buttons write a one-slot JSON command file
  (`dispatch_cmd.json`) that the dispatcher polls. Atomic writes; stale
  presses from before launch are ignored.
- `server.py` — two new endpoints: `POST /dispatch/job/<1-4|charge>` and
  `POST /dispatch/confirm`.
- `index.html` — the 🚚 Dispatcher button plus a control panel: four job
  buttons, "Charge now", and the patient's "Received medication" button.

On the Pi: `sudo python3 server.py` → open the panel → press 🚚 → the robot
drives to the pharmacy and waits; press job buttons as needed. The patient
presses ✅ at the room. STOP still brakes cleanly. (Recognition starts as
"trust the count" — swap in the colour/ArUco recogniser when markers are
mounted at the stations.)

Covered by `tests/test_jobs.py` (job-board semantics, menu rules — runs
anywhere) and `tests/test_dispatch_endpoints.py` (HTTP → board, runs anywhere);
`tests/test_runner.py` / `tests/test_server.py` still cover the framework on
Linux/WSL.

