import os
import re
import shutil
import socket
import struct
import subprocess

from remote.systems import hyprland
from remote.tools import output, run

BUTTONS = {"left": "0xC0", "right": "0xC1", "middle": "0xC2", "back": "0xC3", "forward": "0xC4"}
# codes from linux/input-event-codes.h
KEYS = {"backspace": 14, "enter": 28, "left": 105, "right": 106}
CTRL, SUPER, PAGE_UP, PAGE_DOWN = 29, 125, 104, 109
EV_REL = 2
MOVE = (0, 1)
WHEEL = (6, 8)

SPEAKER = "@DEFAULT_AUDIO_SINK@"
DESKTOP = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
IS_HYPRLAND = not DESKTOP or "hyprland" in DESKTOP


def problems():
    programs = ["ydotool", "wpctl", "playerctl"]
    return [f"{name} is not installed" for name in programs if not shutil.which(name)]


def send_events(axes, dx, dy):
    # what "ydotool mousemove" sends to ydotoold: x, y, then an empty event as the end
    folder = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
    path = os.environ.get("YDOTOOL_SOCKET", f"{folder}/.ydotool_socket")
    events = [(EV_REL, axes[0], dx), (EV_REL, axes[1], dy), (0, 0, 0)]
    # struct input_event: time (not used), type, code, value
    packets = [struct.pack("llHHi", 0, 0, *event) for event in events]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
        s.settimeout(1)
        s.connect(path)
        for packet in packets:
            s.send(packet)


def slide(axes, dx, dy, *more):
    try:
        send_events(axes, dx, dy)
    except (OSError, struct.error):
        run("ydotool", "mousemove", "-x", str(dx), "-y", str(dy), *more)


def move(dx, dy):
    slide(MOVE, dx, dy)


def scroll(dx, dy):
    slide(WHEEL, dx, dy, "-w")


def click(button):
    run("ydotool", "click", BUTTONS[button])


def hold_window():
    # holding SUPER + left click moves the window
    run("ydotool", "key", f"{SUPER}:1")
    run("ydotool", "click", "0x40")


def release_window():
    run("ydotool", "click", "0x80")
    run("ydotool", "key", f"{SUPER}:0")


def press(key, times=1):
    code = KEYS[key]
    run("ydotool", "key", "-d", "10", *[f"{code}:1", f"{code}:0"] * times)


def press_together(*codes):
    down = [f"{code}:1" for code in codes]
    up = [f"{code}:0" for code in reversed(codes)]
    run("ydotool", "key", *down, *up)


def type_text(text):
    if text.isascii():
        run("ydotool", "type", "-d", "10", "-H", "10", "-e", "0", "--", text)
    else:
        # ydotool cannot type accents; the pause lets the app notice the wtype keyboard
        run("wtype", "-s", "100", "-d", "10", "--", text)


def get_volume():
    # wpctl prints "Volume: 0.10 [MUTED]"
    out = output("wpctl", "get-volume", SPEAKER)
    number = re.search(r"\d+\.\d+", out)
    volume = round(float(number[0]) * 100) if number else 0
    return volume, "[MUTED]" in out


def set_volume(percent):
    run("wpctl", "set-volume", SPEAKER, f"{percent}%")


def set_muted(muted):
    run("wpctl", "set-mute", SPEAKER, "1" if muted else "0")


def player(action):
    run("playerctl", action)


def get_song():
    text = "{{status}}\n{{position}}\n{{mpris:length}}\n{{title}}"
    info = output("playerctl", "metadata", "--format", text).split("\n", 3)
    if len(info) != 4:
        return False, "", None
    status, position, length, title = info
    left = None
    # playerctl gives the time in microseconds
    if position.isdecimal() and length.isdecimal() and int(length) > 0:
        left = (int(length) - int(position)) // 1000000
    return status == "Playing", title.strip(), left


def get_windows():
    # only Hyprland tells us which windows are open
    return hyprland.get_windows() if IS_HYPRLAND else ("", [])


def focus_window(address):
    if IS_HYPRLAND:
        hyprland.focus_window(address)


def swipe_workspace(way):
    if IS_HYPRLAND:
        hyprland.swipe_workspace(way)
    elif "kde" in DESKTOP:
        press_together(CTRL, SUPER, KEYS["right" if way == "next" else "left"])
    else:
        # GNOME and others
        press_together(SUPER, PAGE_DOWN if way == "next" else PAGE_UP)


def lock_screen():
    # on Hyprland, hypridle starts the locker, same as SUPER+L
    run("loginctl", "lock-session")


def suspend():
    run("systemctl", "suspend")


def notify(text):
    subprocess.run(["notify-send", "Remote", text], timeout=2)
