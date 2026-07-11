# Car Scripts

Helper scripts for the Yahboom 4WD Smart Car (Raspberry Pi 4B at `192.168.50.1`, user `pi`, Python 2). These are **ours** — safe/observable wrappers around the vendor's stock examples in `~/python/` on the Pi. They are kept here so they survive (the Pi copies live in `/tmp`).

## Access

SSH from this Windows PC using the built-in OpenSSH client: `ssh pi@192.168.50.1` (enable *Settings → Apps → Optional Features → OpenSSH Client* if `ssh` is not found). GPIO scripts need `sudo`. Stop `bluetooth_control` (the mobile-app controller) before running, or it fights for the GPIO. TCP control (`~/python/TCP_Control.py`) binds `:8888` — stop Jupyter first (`sudo fuser -k 8888/tcp`).

## Scripts

- **`tracking_selfstop.py`** — `3.9` line following. Same logic as stock `~/python/tracking.py`, plus: brakes when the line ends (all-white), 30 s cap, clean SIGINT brake, per-0.1 s sensor trace, a `SPEED` scale and pulsed motion for a slow demo crawl. Starts on the **K1** button.
- **`sensor_read.py`** — read-only 4-way line-tracker monitor (~25 s stream). No motion.
- **`sensor_snapshot.py`** — one-shot line-tracker read. No motion. On line ≈ `1 0 0 1`, off line ≈ `1 1 1 1`.
- **`night_patrol.py`** — **Night Guard Patrol** Improvement Experiment. Integrates `3.9` line following (patrol the taped loop), `3.11` ultrasonic + servo scan (intruder detection), RGB (green = patrol, flashing red = alarm), and a `4.4`-style TCP alert channel (port `9000`) to the guard station (Mac). Behaviour: patrol the loop → on obstacle `<30 cm` **stop, scan, alarm, and HOLD** → resume when the intruder clears (sustained) or the guard sends `RESUME`. K1 to start; ends on `120 s` cap, TCP `STOP`, or SIGINT. Optional camera capture is off until the camera is verified (`CAPTURE_PHOTO`). Same pins as `tracking_selfstop.py` + `avoid_safe.py`. **Not yet run on hardware.**
  Guard station (Windows): `powershell -ExecutionPolicy Bypass -File car-scripts\guard-station.ps1` in a second window → watch alerts, type `RESUME` / `STOP`. (Or `ncat 192.168.50.1 9000` if you have Nmap.)
- **`guard-station.ps1`** — Windows/PowerShell console for the guard station: connects to the patrol's TCP channel (port `9000`), prints the live alert stream, and lets you type `RESUME` / `STOP`. No install needed (pure .NET sockets). `-CarIp` / `-Port` params override the defaults.

Run (from Windows PowerShell): `scp car-scripts\tracking_selfstop.py pi@192.168.50.1:/tmp/t.py; ssh pi@192.168.50.1 "sudo python2 -u /tmp/t.py"` (prefer `scp` over a piped `Get-Content` — PowerShell's UTF-16 pipe encoding corrupts the script).

## Verified so far (2026-07-08)

`3.4` servo+RGB · `3.9` line tracking · `4.4` TCP control — all pass. `3.11` ultrasonic+servo avoidance next. See `../docs/verification-evidence.md`.

## Planned: web control UI

Build a small **web UI** (buttons in a browser) to trigger these behaviours by hand during the Acceptance Defense demo — line-follow, obstacle-avoid, RGB, servo, etc. Natural fit with the `4.4` TCP interface (`~/python/TCP_Control.py`, port 8888, `$...#` command frames) and counts as a score-boosting feature for the Track One Improvement Experiment. Command frames already known: `$4WD,CLR<r>,CLG<g>,CLB<b>#` (RGB), `$4WD,PTZ<deg>#` (gimbal); wheel frames are the 10-field `$<d>,...#` form.
