import math
import threading
import time

from remote.tools import output, run, start_timer

MINUTE = 60

sleep_timer = None
sleep_end = 0
lock = threading.Lock()


def lock_screen():
    # hypridle starts the locker, same as SUPER+L
    run("loginctl", "lock-session")


def set_sleep(query):
    global sleep_timer, sleep_end
    if query not in ("0", "15", "30", "60"):
        return
    with lock:
        if sleep_timer:
            sleep_timer.cancel()
        sleep_timer = None
        sleep_end = 0
        if query != "0":
            seconds = int(query) * MINUTE
            sleep_end = time.monotonic() + seconds
            sleep_timer = start_timer(seconds, go_sleep)


def go_sleep():
    global sleep_timer, sleep_end
    with lock:
        # the timer was cancelled or replaced just now
        if not sleep_end or time.monotonic() < sleep_end:
            return
        sleep_timer = None
        sleep_end = 0
    output("playerctl", "pause")
    run("systemctl", "suspend")


def minutes_left():
    end = sleep_end
    if not end:
        return 0
    return max(0, math.ceil((end - time.monotonic()) / MINUTE))
