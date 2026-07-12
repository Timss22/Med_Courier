#-*- coding:UTF-8 -*-
# Multi-room DISPATCHER -- WebUI entry point (python3).
#
# Launched by the framework when the operator presses the "Dispatcher" button
# (server.py -> runner.py -> this file). The robot goes to the pharmacy, then
# waits for jobs pressed in the WebUI (POST /dispatch/job/<n> -> dispatch_cmd.json
# -> JobBoard.poll here). At a room it waits for the patient's "received
# medication" button (POST /dispatch/confirm). "charge" (or a long silence) sends
# it back to the dock. STOP in the WebUI still works: SIGINT -> clean brake.
#
# Recognition: a CameraColorRecognizer is wired in from the start -- it is safe
# by design. If the camera/cv2/cards are absent it returns None and the
# Dispatcher just trusts the feature count (logged as "no marker seen"). Once
# coloured cards are mounted, arrivals are cross-checked automatically; for
# printed markers swap it for ArucoRecognizer -- nothing else changes.
import time

from hospital.dispatch import Dispatcher
from hospital.jobs import CHARGE, JOB_MENU, JobBoard
from hospital.perception.recognition import CameraColorRecognizer

JOB_WAIT_SEC = 300.0        # how long to sit at the pharmacy waiting for a job
                            # before giving up and going to charge


def main():
    board = JobBoard()      # snapshot now: button presses before launch are stale

    def choose_job():
        print("WAITING_FOR_JOB (press a job button in the WebUI; %.0fs max)"
              % JOB_WAIT_SEC)
        t0 = time.time()
        while time.time() - t0 < JOB_WAIT_SEC:
            cmd = board.poll(("job",))
            if cmd is not None:
                v = cmd["value"]
                if v == CHARGE:
                    print("JOB: charge now")
                    return None
                label, itinerary = JOB_MENU[int(v) - 1]
                print("JOB: %s" % label)
                return list(itinerary)
            time.sleep(0.2)
        print("no job arrived -> going to charge")
        return None

    def patient_confirm(_station):
        return board.poll(("confirm",)) is not None

    d = Dispatcher(choose_job=choose_job, patient_confirm=patient_confirm,
                   recognizer=CameraColorRecognizer())
    try:
        d.run()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            d.shutdown()
        finally:
            if hasattr(d.gpio, "cleanup"):
                d.gpio.cleanup()


if __name__ == "__main__":
    main()
