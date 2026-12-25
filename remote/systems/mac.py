import ctypes
import functools
import json
import subprocess
import threading
import time
from ctypes import POINTER, byref, c_bool, c_char_p, c_double, c_float, c_int, c_int32, c_int64
from ctypes import c_long, c_short, c_uint8, c_uint16, c_uint32, c_uint64, c_ulong, c_void_p

from remote.tools import start_timer


class Point(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double)]


class Rect(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double), ("width", c_double), ("height", c_double)]


class Address(ctypes.Structure):
    # AudioObjectPropertyAddress
    _fields_ = [("selector", c_uint32), ("scope", c_uint32), ("element", c_uint32)]


def load(path, functions):
    # for each function: the result, then the arguments
    lib = ctypes.CDLL(path)
    for name, (result, *args) in functions.items():
        function = getattr(lib, name)
        function.restype = result
        function.argtypes = args
    return lib


FRAMEWORKS = "/System/Library/Frameworks/"

core = load(FRAMEWORKS + "CoreFoundation.framework/CoreFoundation", {
    "CFRelease": (None, c_void_p),
    "CFStringCreateWithCString": (c_void_p, c_void_p, c_char_p, c_uint32),
    "CFStringGetCString": (c_uint8, c_void_p, c_char_p, c_long, c_uint32),
    "CFArrayGetCount": (c_long, c_void_p),
    "CFArrayGetValueAtIndex": (c_void_p, c_void_p, c_long),
    "CFDictionaryGetValue": (c_void_p, c_void_p, c_void_p),
    "CFNumberGetValue": (c_uint8, c_void_p, c_long, c_void_p),
})

# CoreGraphics and Accessibility
screen = load(FRAMEWORKS + "ApplicationServices.framework/ApplicationServices", {
    "CGEventCreate": (c_void_p, c_void_p),
    "CGEventGetLocation": (Point, c_void_p),
    "CGEventCreateMouseEvent": (c_void_p, c_void_p, c_uint32, Point, c_uint32),
    "CGEventCreateScrollWheelEvent2": (c_void_p, c_void_p, c_uint32, c_uint32, c_int32, c_int32, c_int32),
    "CGEventCreateKeyboardEvent": (c_void_p, c_void_p, c_uint16, c_bool),
    "CGEventKeyboardSetUnicodeString": (None, c_void_p, c_ulong, c_char_p),
    "CGEventSetFlags": (None, c_void_p, c_uint64),
    "CGEventSetIntegerValueField": (None, c_void_p, c_uint32, c_int64),
    "CGEventPost": (None, c_uint32, c_void_p),
    "CGGetActiveDisplayList": (c_int32, c_uint32, POINTER(c_uint32), POINTER(c_uint32)),
    "CGDisplayBounds": (Rect, c_uint32),
    "CGWindowListCopyWindowInfo": (c_void_p, c_uint32, c_uint32),
    "AXIsProcessTrusted": (c_uint8,),
    "AXUIElementCreateSystemWide": (c_void_p,),
    "AXUIElementCreateApplication": (c_void_p, c_int),
    "AXUIElementSetMessagingTimeout": (c_int32, c_void_p, c_float),
    "AXUIElementCopyElementAtPosition": (c_int32, c_void_p, c_float, c_float, POINTER(c_void_p)),
    "AXUIElementCopyAttributeValue": (c_int32, c_void_p, c_void_p, POINTER(c_void_p)),
    "AXUIElementIsAttributeSettable": (c_int32, c_void_p, c_void_p, POINTER(c_uint8)),
    "AXUIElementSetAttributeValue": (c_int32, c_void_p, c_void_p, c_void_p),
    "AXValueCreate": (c_void_p, c_uint32, c_void_p),
    "AXValueGetValue": (c_uint8, c_void_p, c_uint32, c_void_p),
})

# the main volume ("vmvc") belongs to AudioToolbox
ctypes.CDLL(FRAMEWORKS + "AudioToolbox.framework/AudioToolbox")
audio = load(FRAMEWORKS + "CoreAudio.framework/CoreAudio", {
    "AudioObjectHasProperty": (c_uint8, c_uint32, POINTER(Address)),
    "AudioObjectGetPropertyData":
        (c_int32, c_uint32, POINTER(Address), c_uint32, c_void_p, POINTER(c_uint32), c_void_p),
    "AudioObjectSetPropertyData":
        (c_int32, c_uint32, POINTER(Address), c_uint32, c_void_p, c_uint32, c_void_p),
})

# NSEvent is in AppKit
ctypes.CDLL(FRAMEWORKS + "AppKit.framework/AppKit")
objc = load("/usr/lib/libobjc.A.dylib", {
    "objc_getClass": (c_void_p, c_char_p),
    "sel_registerName": (c_void_p, c_char_p),
    "objc_autoreleasePoolPush": (c_void_p,),
    "objc_autoreleasePoolPop": (None, c_void_p),
})

processes = load("/usr/lib/libSystem.B.dylib", {
    "proc_listallpids": (c_int, c_void_p, c_int),
    "proc_name": (c_int, c_int, c_void_p, c_uint32),
})

UTF8 = 0x08000100
# CGEventTypes.h
MOVED = 5
CLICK_COUNT = 1
LINE = 1
CONTROL, COMMAND = 0x40000, 0x100000
# real arrow keys have these two flags, the shortcuts for Spaces need them
ARROW = 0x200000 | 0x800000
# button number, event for down, event for up
BUTTONS = {"left": (0, 1, 2), "right": (1, 3, 4), "middle": (2, 25, 26)}
# codes from HIToolbox/Events.h
KEYS = {"backspace": 0x33, "enter": 0x24, "left": 0x7B, "right": 0x7C}
MODIFIERS = {CONTROL: 0x3B, COMMAND: 0x37}
KEY_Q, KEY_BACK, KEY_FORWARD = 0x0C, 0x21, 0x1E
# codes from hidsystem/ev_keymap.h
MEDIA_KEYS = {"play-pause": 16, "next": 17, "previous": 18}

LINES_PER_STEP = 3
DOUBLE_CLICK = 0.5
KEY_PAUSE = 0.01
MAX_UNITS = 20

mouse_lock = threading.RLock()
last_point, last_post = None, 0
last_click = ("", None, 0, 0)
# the window that follows the mouse and its distance from the mouse
grabbed = None


def problems():
    if screen.AXIsProcessTrusted():
        return []
    return ["no Accessibility permission: turn on your terminal (or Python) in "
            "System Settings > Privacy & Security > Accessibility, then start the server again"]


def release(thing):
    if thing:
        core.CFRelease(thing)


@functools.lru_cache
def cf_text(text):
    # only for fixed names, kept until the program ends
    return core.CFStringCreateWithCString(None, text.encode(), UTF8)


def limit(number, most):
    return max(-most, min(most, number))


def post(event):
    if not event:
        raise OSError("macOS did not create the event")
    screen.CGEventPost(0, event)
    release(event)


# mouse

def mouse_position():
    # right after an event, macOS may still give the old position
    if last_point and time.monotonic() - last_post < 0.05:
        return last_point
    event = screen.CGEventCreate(None)
    if not event:
        raise OSError("cannot read the mouse position")
    point = screen.CGEventGetLocation(event)
    release(event)
    return point


def get_screens():
    ids = (c_uint32 * 16)()
    count = c_uint32()
    if screen.CGGetActiveDisplayList(16, ids, byref(count)):
        return []
    return [screen.CGDisplayBounds(ids[i]) for i in range(count.value)]


def keep_on_screens(x, y):
    # the closest point that is on a screen
    points = []
    for s in get_screens():
        points.append((max(s.x, min(x, s.x + s.width - 1)), max(s.y, min(y, s.y + s.height - 1))))
    return min(points, key=lambda p: (p[0] - x) ** 2 + (p[1] - y) ** 2, default=(x, y))


def move(dx, dy):
    global last_point, last_post
    if not dx and not dy:
        return
    with mouse_lock:
        old = mouse_position()
        point = Point(*keep_on_screens(old.x + limit(dx, 10000), old.y + limit(dy, 10000)))
        post(screen.CGEventCreateMouseEvent(None, MOVED, point, 0))
        last_point, last_post = point, time.monotonic()
        if grabbed:
            window, left, top = grabbed
            set_position(window, point.x + left, point.y + top)


def scroll(dx, dy):
    # macOS scrolls left for positive numbers
    lines_x, lines_y = -limit(dx, 100) * LINES_PER_STEP, limit(dy, 100) * LINES_PER_STEP
    post(screen.CGEventCreateScrollWheelEvent2(None, LINE, 2, lines_y, lines_x, 0))


def count_clicks(button, point):
    # macOS does not count the clicks of a program, 2 means double click
    global last_click
    name, old, when, count = last_click
    now = time.monotonic()
    near = old and abs(point.x - old.x) < 5 and abs(point.y - old.y) < 5
    count = count + 1 if name == button and near and now - when < DOUBLE_CLICK else 1
    last_click = (button, point, now, count)
    return count


def click(button):
    if button in ("back", "forward"):
        # many apps ignore mouse buttons 4 and 5
        tap(KEY_BACK if button == "back" else KEY_FORWARD, COMMAND)
        return
    number, down, up = BUTTONS[button]
    with mouse_lock:
        point = mouse_position()
        count = count_clicks(button, point)
        for kind in (down, up):
            event = screen.CGEventCreateMouseEvent(None, kind, point, number)
            screen.CGEventSetIntegerValueField(event, CLICK_COUNT, count)
            post(event)


# moving a window, with the Accessibility functions

def get_attribute(element, name):
    value = c_void_p()
    if screen.AXUIElementCopyAttributeValue(element, cf_text(name), byref(value)):
        return None
    return value.value


def get_position(window):
    settable = c_uint8()
    screen.AXUIElementIsAttributeSettable(window, cf_text("AXPosition"), byref(settable))
    value = get_attribute(window, "AXPosition") if settable.value else None
    if not value:
        return None
    point = Point()
    good = screen.AXValueGetValue(value, 1, byref(point))
    release(value)
    return point if good else None


def set_position(window, x, y):
    value = screen.AXValueCreate(1, byref(Point(x, y)))
    if value:
        screen.AXUIElementSetAttributeValue(window, cf_text("AXPosition"), value)
        release(value)


def find_window(point):
    everything = screen.AXUIElementCreateSystemWide()
    if not everything:
        return None
    # do not wait long for an app that is stuck
    screen.AXUIElementSetMessagingTimeout(everything, 1)
    found = c_void_p()
    error = screen.AXUIElementCopyElementAtPosition(everything, point.x, point.y, byref(found))
    release(everything)
    if error or not found.value:
        return None
    window = get_attribute(found.value, "AXWindow")
    if not window:
        # maybe it is the window itself
        return found.value
    release(found.value)
    return window


def hold_window():
    global grabbed
    with mouse_lock:
        release_window()
        mouse = mouse_position()
        window = find_window(mouse)
        corner = get_position(window) if window else None
        if corner:
            grabbed = (window, corner.x - mouse.x, corner.y - mouse.y)
        else:
            release(window)


def release_window():
    global grabbed
    with mouse_lock:
        if grabbed:
            release(grabbed[0])
        grabbed = None


# keyboard

def send_key(code, down, flags=0, text=b""):
    event = screen.CGEventCreateKeyboardEvent(None, code, down)
    screen.CGEventSetFlags(event, flags)
    if text:
        screen.CGEventKeyboardSetUnicodeString(event, len(text) // 2, text)
    post(event)


def tap(code, *modifiers, flags=0, text=b""):
    held = 0
    for modifier in modifiers:
        held |= modifier
        send_key(MODIFIERS[modifier], True, held)
    send_key(code, True, held | flags, text)
    send_key(code, False, held | flags, text)
    for modifier in reversed(modifiers):
        held &= ~modifier
        send_key(MODIFIERS[modifier], False, held)
    time.sleep(KEY_PAUSE)


def press(key, times=1):
    for _ in range(times):
        tap(KEYS[key], flags=ARROW if key in ("left", "right") else 0)


def split_text(text):
    # an event has room for 20 UTF-16 units, an emoji needs at least 2
    part = b""
    for letter in text:
        code = letter.encode("utf-16-le")
        if len(part + code) > MAX_UNITS * 2:
            yield part
            part = b""
        part += code
    if part:
        yield part


def type_text(text):
    for number, line in enumerate(text.replace("\r\n", "\n").split("\n")):
        if number:
            press("enter")
        for part in split_text(line):
            tap(0, text=part)


# sound

def audio_address(selector, scope):
    # CoreAudio names are 4 letters kept in a number
    return Address(int.from_bytes(selector, "big"), int.from_bytes(scope, "big"), 0)


def has_audio(device, selector):
    return bool(audio.AudioObjectHasProperty(device, byref(audio_address(selector, b"outp"))))


def read_audio(device, selector, scope, kind):
    value = kind()
    size = c_uint32(ctypes.sizeof(value))
    error = audio.AudioObjectGetPropertyData(device, byref(audio_address(selector, scope)), 0, None,
                                             byref(size), byref(value))
    return kind().value if error else value.value


def write_audio(device, selector, value):
    error = audio.AudioObjectSetPropertyData(device, byref(audio_address(selector, b"outp")), 0, None,
                                             ctypes.sizeof(value), byref(value))
    if error:
        raise OSError(f"macOS did not change the sound (error {error})")


def get_speaker():
    # 1 is the system object
    return read_audio(1, b"dOut", b"glob", c_uint32)


def get_volume():
    speaker = get_speaker()
    volume = read_audio(speaker, b"vmvc", b"outp", c_float) if has_audio(speaker, b"vmvc") else 0
    muted = read_audio(speaker, b"mute", b"outp", c_uint32) if has_audio(speaker, b"mute") else 0
    return round(volume * 100), bool(muted)


def set_volume(percent):
    speaker = get_speaker()
    if not has_audio(speaker, b"vmvc"):
        raise OSError("this speaker has no volume control")
    write_audio(speaker, b"vmvc", c_float(percent / 100))


def set_muted(muted):
    speaker = get_speaker()
    if has_audio(speaker, b"mute"):
        write_audio(speaker, b"mute", c_uint32(1 if muted else 0))
    elif muted:
        set_volume(0)


# music

# process name and bundle id
PLAYERS = {"Music": "com.apple.Music", "Spotify": "com.spotify.client"}
NO_SONG = (False, "", None)
SONG_AGE = 4

# Spotify gives the length in milliseconds
SONG_SCRIPT = """
function run(ids) {
    let song = null
    for (const id of ids) {
        try {
            const app = Application(id)
            if (!app.running() || app.playerState() === "stopped") continue
            const playing = app.playerState() === "playing"
            if (song && !playing) continue
            const track = app.currentTrack
            const length = track.duration() / (id === "com.spotify.client" ? 1000 : 1)
            song = [playing, track.name(), length > 0 ? length - app.playerPosition() : null]
            if (playing) break
        } catch (e) {}
    }
    return JSON.stringify(song)
}
"""

PAUSE_SCRIPT = """
function run(ids) {
    for (const id of ids) {
        try {
            const app = Application(id)
            if (app.running() && app.playerState() === "playing") app.pause()
        } catch (e) {}
    }
}
"""

song_lock = threading.Lock()
# when the song was read and when to read it again
song, song_time, next_read, reading = NO_SONG, 0, 0, False


def open_players():
    # asking the system for process names never starts a player
    room = processes.proc_listallpids(None, 0) + 100
    pids = (c_int * room)()
    count = processes.proc_listallpids(pids, ctypes.sizeof(pids))
    name = ctypes.create_string_buffer(64)
    found = set()
    for pid in pids[:max(0, count)]:
        if processes.proc_name(pid, name, len(name)) > 0:
            found.add(name.value.decode(errors="replace"))
    return [app for process, app in PLAYERS.items() if process in found]


def ask_players(script, apps, timeout):
    cmd = ["osascript", "-l", "JavaScript", "-e", script, *apps]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return ""
    return res.stdout if res.returncode == 0 else ""


def read_song(apps):
    global song, song_time, next_read, reading
    new = NO_SONG
    try:
        # the first time, macOS asks the user for permission and the script waits
        playing, title, left = json.loads(ask_players(SONG_SCRIPT, apps, 60))
        new = (bool(playing), str(title).strip(), None if left is None else int(left))
    except (ValueError, TypeError):
        pass
    finally:
        with song_lock:
            song, song_time, reading = new, time.monotonic(), False
            next_read = song_time + SONG_AGE


def get_song():
    # osascript is slow, so it runs in the background and the last answer is used
    global reading
    apps = open_players()
    if not apps:
        return NO_SONG
    now = time.monotonic()
    with song_lock:
        if not reading and now >= next_read:
            reading = True
            start_timer(0, functools.partial(read_song, apps))
        playing, title, left = song
        if playing and left is not None:
            left = max(0, left - int(now - song_time))
    return playing, title, left


def send(target, name, result, types, *args):
    # call an Objective-C method; objc_msgSend needs the exact types each time
    function = ctypes.CFUNCTYPE(result, c_void_p, c_void_p, *types)(("objc_msgSend", objc))
    return function(target, objc.sel_registerName(name), *args)


def media_key(key):
    method = (b"otherEventWithType:location:modifierFlags:timestamp:windowNumber:"
              b"context:subtype:data1:data2:")
    types = (c_ulong, Point, c_ulong, c_double, c_long, c_void_p, c_short, c_long, c_long)
    pool = objc.objc_autoreleasePoolPush()
    try:
        # 0xA is key down, 0xB is key up
        for state in (0xA00, 0xB00):
            event = send(objc.objc_getClass(b"NSEvent"), method, c_void_p, types,
                         14, Point(0, 0), state, 0, 0, None, 8, key << 16 | state, -1)
            real = send(event, b"CGEvent", c_void_p, ())
            if not real:
                raise OSError("macOS did not create the media key")
            # the event belongs to NSEvent, so it is not released here
            screen.CGEventPost(0, real)
    finally:
        objc.objc_autoreleasePoolPop(pool)


def player(action):
    global next_read
    if action == "pause":
        # the media key could start stopped music, so only known players are paused
        apps = open_players()
        if apps:
            ask_players(PAUSE_SCRIPT, apps, 5)
    else:
        media_key(MEDIA_KEYS[action])
    with song_lock:
        # the player needs a moment to change the song
        next_read = time.monotonic() + 0.5


# windows

def get_number(info, key, kind, code):
    number = core.CFDictionaryGetValue(info, c_void_p.in_dll(screen, key))
    value = kind()
    if number:
        core.CFNumberGetValue(number, code, byref(value))
    return value.value


def get_owner(info):
    name = core.CFDictionaryGetValue(info, c_void_p.in_dll(screen, "kCGWindowOwnerName"))
    text = ctypes.create_string_buffer(512)
    if name:
        core.CFStringGetCString(name, text, len(text), UTF8)
    return text.value.decode(errors="replace") or "App"


def get_windows():
    # 1 = only what is visible, 16 = without the desktop; the front window comes first
    windows = screen.CGWindowListCopyWindowInfo(1 | 16, 0)
    if not windows:
        return "", []
    apps = {}
    for i in range(core.CFArrayGetCount(windows)):
        info = core.CFArrayGetValueAtIndex(windows, i)
        # normal windows have layer 0; the menu bar, the Dock and others do not
        if get_number(info, "kCGWindowLayer", c_int64, 4) or not get_number(info, "kCGWindowAlpha", c_double, 6):
            continue
        pid = get_number(info, "kCGWindowOwnerPID", c_int64, 4)
        if pid > 0 and pid not in apps:
            apps[pid] = get_owner(info)
    release(windows)

    current = next(iter(apps), None)
    found = [{"id": hex(pid), "name": name, "active": pid == current} for pid, name in apps.items()]
    # same order every time, not the order of the last use
    found.sort(key=lambda w: (w["name"].lower(), w["id"]))
    return apps.get(current, ""), found


def focus_window(address):
    pid = int(address, 16)
    if not 0 < pid < 2 ** 31:
        return
    app = screen.AXUIElementCreateApplication(pid)
    if not app:
        raise OSError("this app is not open")
    screen.AXUIElementSetMessagingTimeout(app, 1)
    yes = c_void_p.in_dll(core, "kCFBooleanTrue")
    error = screen.AXUIElementSetAttributeValue(app, cf_text("AXFrontmost"), yes)
    release(app)
    if error:
        raise OSError(f"cannot show this app (error {error})")


def swipe_workspace(way):
    # Control + arrow, the default shortcut for Spaces
    tap(KEYS["right" if way == "next" else "left"], CONTROL, flags=ARROW)


# system

def lock_screen():
    # a private function of macOS; if it is missing, use the shortcut Control + Command + Q
    try:
        lock = ctypes.CDLL("/System/Library/PrivateFrameworks/login.framework/Versions/Current/login")
        lock.SACLockScreenImmediate.restype = c_int
        lock.SACLockScreenImmediate.argtypes = []
        if lock.SACLockScreenImmediate() == 0:
            return
    except (OSError, AttributeError):
        pass
    tap(KEY_Q, CONTROL, COMMAND)


def suspend():
    if subprocess.run(["pmset", "sleepnow"]).returncode:
        raise OSError("macOS did not go to sleep")


def notify(text):
    script = 'on run argv\ndisplay notification (item 1 of argv) with title "Remote"\nend run'
    try:
        subprocess.run(["osascript", "-e", script, text], stdout=subprocess.DEVNULL, timeout=2)
    except subprocess.TimeoutExpired:
        raise OSError("the notification took too long") from None
