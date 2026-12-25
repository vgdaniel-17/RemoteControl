import threading
import time

from remote.tools import run, start_timer

BUTTONS = {
    "/click": "0xC0",
    "/right": "0xC1",
    "/middle": "0xC2",
    "/back": "0xC3",
    "/forward": "0xC4",
}
HOLD = 5

held = False
last_move = 0
lock = threading.Lock()


def click(path):
    run("ydotool", "click", BUTTONS[path])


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
        dx, dy = distance
        run("ydotool", "mousemove", "-x", str(dx), "-y", str(dy))


def scroll(query):
    distance = read_distance(query)
    if distance:
        dx, dy = distance
        run("ydotool", "mousemove", "-x", str(dx), "-y", str(dy), "-w")


def grab():
    # holding SUPER + left click moves the window
    global held, last_move
    with lock:
        last_move = time.monotonic()
        if held:
            return
        held = True
        start_timer(HOLD, check_grab)
        run("ydotool", "key", "125:1")
        run("ydotool", "click", "0x40")


def drop():
    with lock:
        release()


def release():
    global held
    if held:
        held = False
        run("ydotool", "click", "0x80")
        run("ydotool", "key", "125:0")


def check_grab():
    # if the phone disappears, SUPER does not stay pressed
    with lock:
        left = last_move + HOLD - time.monotonic()
        if held and left > 0:
            start_timer(left, check_grab)
        else:
            release()
