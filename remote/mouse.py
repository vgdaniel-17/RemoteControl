import threading
import time

from remote.systems import system
from remote.tools import start_timer

HOLD = 5

held = False
last_move = 0
lock = threading.Lock()


def read_distance(query):
    # "dx=3&dy=-5" becomes (3, -5)
    try:
        params = dict(p.split("=") for p in query.split("&"))
        return int(params["dx"]), int(params["dy"])
    except (KeyError, ValueError):
        return None


def move(query):
    global last_move
    last_move = time.monotonic()
    distance = read_distance(query)
    if distance:
        system.move(*distance)


def scroll(query):
    distance = read_distance(query)
    if distance:
        system.scroll(*distance)


def grab():
    global held, last_move
    with lock:
        last_move = time.monotonic()
        if held:
            return
        held = True
        start_timer(HOLD, check_grab)
        system.hold_window()


def drop():
    with lock:
        release()


def release():
    global held
    if held:
        held = False
        system.release_window()


def check_grab():
    # if the phone disappears, the window does not stay grabbed
    with lock:
        left = last_move + HOLD - time.monotonic()
        if held and left > 0:
            start_timer(left, check_grab)
        else:
            release()
