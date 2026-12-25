import ctypes
import sys
import threading
import time
from contextlib import contextmanager
from ctypes import HRESULT, POINTER, byref, c_float, c_size_t, c_ubyte, c_void_p, sizeof
from ctypes.wintypes import (
    BOOL, DWORD, HANDLE, HWND, INT, LONG, LPARAM, LPCWSTR, LPWSTR, POINT, RECT, UINT, WCHAR, WORD, WPARAM,
)
from pathlib import PureWindowsPath

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
powrprof = ctypes.WinDLL("powrprof", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
ole32 = ctypes.WinDLL("ole32")

# flags for press and release, and the number of the extra button
BUTTONS = {
    "left": (0x2, 0x4, 0),
    "right": (0x8, 0x10, 0),
    "middle": (0x20, 0x40, 0),
    "back": (0x80, 0x100, 1),
    "forward": (0x80, 0x100, 2),
}
MOVE, WHEEL, HWHEEL = 0x1, 0x800, 0x1000
WHEEL_STEP = 120

# virtual key codes
KEYS = {"backspace": 0x08, "enter": 0x0D, "left": 0x25, "right": 0x27}
MEDIA = {"next": 0xB0, "previous": 0xB1, "play-pause": 0xB3, "pause": 0xB3}
CTRL, WIN = 0x11, 0x5B
# keys that also need the "extended" flag
EXTENDED = (0x25, 0x27, 0x5B, 0xB0, 0xB1, 0xB3)
KEY_EXTENDED, KEY_UP, KEY_UNICODE = 1, 2, 4

# the desktop and the taskbar are windows too
SHELL = ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow")
NAMES = {
    "applicationframehost": "App",
    "cmd": "Terminal",
    "code": "VS Code",
    "conhost": "Terminal",
    "explorer": "Files",
    "ms-teams": "Teams",
    "msedge": "Edge",
    "olk": "Outlook",
    "powerpnt": "PowerPoint",
    "powershell": "Terminal",
    "pwsh": "Terminal",
    "taskmgr": "Task Manager",
    "vlc": "VLC",
    "windowsterminal": "Terminal",
    "winword": "Word",
}

# the window being dragged: its handle, its corner and the cursor at the start
dragged = None


class MouseInput(ctypes.Structure):
    _fields_ = [("dx", LONG), ("dy", LONG), ("data", DWORD), ("flags", DWORD),
                ("time", DWORD), ("extra", c_size_t)]


class KeyInput(ctypes.Structure):
    _fields_ = [("key", WORD), ("scan", WORD), ("flags", DWORD), ("time", DWORD), ("extra", c_size_t)]


class AnyInput(ctypes.Union):
    _fields_ = [("mouse", MouseInput), ("keyboard", KeyInput)]


class Input(ctypes.Structure):
    _fields_ = [("type", DWORD), ("any", AnyInput)]


class Guid(ctypes.Structure):
    _fields_ = [("a", DWORD), ("b", WORD), ("c", WORD), ("d", c_ubyte * 8)]


class NotifyIcon(ctypes.Structure):
    _fields_ = [("size", DWORD), ("window", HWND), ("id", UINT), ("flags", UINT), ("message", UINT),
                ("icon", HANDLE), ("tip", WCHAR * 128), ("state", DWORD), ("state_mask", DWORD),
                ("info", WCHAR * 256), ("version", UINT), ("title", WCHAR * 64), ("info_flags", DWORD),
                ("guid", Guid), ("balloon_icon", HANDLE)]


class Privilege(ctypes.Structure):
    _fields_ = [("count", DWORD), ("low", DWORD), ("high", LONG), ("attributes", DWORD)]


WindowCallback = ctypes.WINFUNCTYPE(BOOL, HWND, LPARAM)


def declare(dll, result, **functions):
    # without types, ctypes cuts 64-bit handles to 32 bits
    for name, types in functions.items():
        func = getattr(dll, name)
        func.restype = result
        func.argtypes = types


declare(user32, BOOL,
        GetCursorPos=[POINTER(POINT)],
        SetCursorPos=[INT, INT],
        GetWindowRect=[HWND, POINTER(RECT)],
        SetWindowPos=[HWND, HWND, INT, INT, INT, INT, UINT],
        ShowWindow=[HWND, INT],
        ShowWindowAsync=[HWND, INT],
        SetForegroundWindow=[HWND],
        IsWindowVisible=[HWND],
        IsIconic=[HWND],
        IsZoomed=[HWND],
        IsHungAppWindow=[HWND],
        EnumWindows=[WindowCallback, LPARAM],
        PostMessageW=[HWND, UINT, WPARAM, LPARAM],
        DestroyWindow=[HWND],
        LockWorkStation=[])
declare(user32, HWND,
        GetForegroundWindow=[],
        WindowFromPoint=[POINT],
        GetAncestor=[HWND, UINT],
        GetWindow=[HWND, UINT],
        GetLastActivePopup=[HWND],
        CreateWindowExW=[DWORD, LPCWSTR, LPCWSTR, DWORD, INT, INT, INT, INT, HWND, HANDLE, HANDLE, c_void_p])
declare(user32, INT,
        GetSystemMetrics=[INT],
        GetWindowTextW=[HWND, LPWSTR, INT],
        GetClassNameW=[HWND, LPWSTR, INT])
declare(user32, UINT, SendInput=[UINT, POINTER(Input), INT], MapVirtualKeyW=[UINT, UINT])
declare(user32, LONG, GetWindowLongW=[HWND, INT])
declare(user32, DWORD, GetWindowThreadProcessId=[HWND, POINTER(DWORD)])
declare(user32, HANDLE, LoadIconW=[HANDLE, c_void_p])
declare(kernel32, HANDLE, OpenProcess=[DWORD, BOOL, DWORD], GetCurrentProcess=[])
declare(kernel32, BOOL,
        CloseHandle=[HANDLE],
        QueryFullProcessImageNameW=[HANDLE, DWORD, LPWSTR, POINTER(DWORD)])
declare(advapi32, BOOL,
        OpenProcessToken=[HANDLE, DWORD, POINTER(HANDLE)],
        LookupPrivilegeValueW=[LPCWSTR, LPCWSTR, c_void_p],
        AdjustTokenPrivileges=[HANDLE, BOOL, POINTER(Privilege), DWORD, c_void_p, c_void_p])
declare(powrprof, c_ubyte, SetSuspendState=[c_ubyte, c_ubyte, c_ubyte])
declare(shell32, BOOL, Shell_NotifyIconW=[DWORD, POINTER(NotifyIcon)])
declare(dwmapi, LONG, DwmGetWindowAttribute=[HWND, DWORD, c_void_p, DWORD])
# a bad HRESULT raises OSError
declare(ole32, HRESULT,
        CoInitializeEx=[c_void_p, DWORD],
        CLSIDFromString=[LPCWSTR, POINTER(Guid)],
        CoCreateInstance=[POINTER(Guid), c_void_p, DWORD, POINTER(Guid), POINTER(c_void_p)])
declare(ole32, None, CoUninitialize=[])


def use_real_pixels():
    # -4 = per monitor v2; otherwise Windows scales the coordinates on zoomed screens
    try:
        declare(user32, BOOL, SetProcessDpiAwarenessContext=[HANDLE])
        user32.SetProcessDpiAwarenessContext(-4)
    except AttributeError:
        # Windows 10 older than 1703
        user32.SetProcessDPIAware()


use_real_pixels()


def check(ok):
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())


def problems():
    found = []
    if sys.getwindowsversion().major < 10:
        found.append("Windows 10 or newer is needed")
    try:
        with speaker(VOLUME):
            pass
    except OSError:
        found.append("no sound device found, the volume will not work")
    return found


# mouse

def send(events):
    ctypes.set_last_error(0)
    check(user32.SendInput(len(events), (Input * len(events))(*events), sizeof(Input)) == len(events))


def mouse_event(flags, dx=0, dy=0, data=0):
    return Input(0, AnyInput(mouse=MouseInput(dx, dy, data, flags)))


def cursor():
    point = POINT()
    check(user32.GetCursorPos(byref(point)))
    return point.x, point.y


def move(dx, dy):
    # SendInput would add the mouse acceleration and may finish later
    x, y = cursor()
    x, y = x + dx, y + dy
    check(user32.SetCursorPos(x, y))
    drag(x, y)
    # an empty move, so the screen wakes up like from a real mouse
    send([mouse_event(MOVE)])


def scroll(dx, dy):
    if dy:
        send([mouse_event(WHEEL, data=dy * WHEEL_STEP)])
    if dx:
        send([mouse_event(HWHEEL, data=dx * WHEEL_STEP)])


def click(button):
    # for left-handed people Windows swaps the buttons again
    if button in ("left", "right") and user32.GetSystemMetrics(23):
        button = "right" if button == "left" else "left"
    down, up, data = BUTTONS[button]
    send([mouse_event(down, data=data), mouse_event(up, data=data)])


def hold_window():
    # Windows has no SUPER + drag, so move() also moves the window
    global dragged
    x, y = cursor()
    window = user32.GetAncestor(user32.WindowFromPoint(POINT(x, y)), 2)
    if not window or class_name(window) in SHELL or user32.IsHungAppWindow(window):
        return
    try:
        bring_front(window)
    except OSError:
        pass
    maximized = user32.IsZoomed(window)
    if maximized:
        user32.ShowWindow(window, 9)
    rect = RECT()
    check(user32.GetWindowRect(window, byref(rect)))
    left, top = rect.left, rect.top
    if maximized:
        # the small window comes under the cursor, held by its title
        left, top = x - (rect.right - rect.left) // 2, y - 15
    dragged = window, left, top, x, y
    drag(x, y)


def drag(x, y):
    held = dragged
    if held:
        window, left, top, start_x, start_y = held
        # keep size, order and focus; do not wait for the app
        user32.SetWindowPos(window, None, left + x - start_x, top + y - start_y, 0, 0, 0x4015)


def release_window():
    global dragged
    try:
        # the cursor stops at the edge of the screen, the window may be further
        drag(*cursor())
    finally:
        dragged = None


# keyboard

def key_event(key, up=False):
    flags = (KEY_EXTENDED if key in EXTENDED else 0) | (KEY_UP if up else 0)
    return Input(1, AnyInput(keyboard=KeyInput(key, user32.MapVirtualKeyW(key, 0), flags)))


def tap(*keys):
    # pressed in order, released backwards
    return [key_event(key) for key in keys] + [key_event(key, True) for key in reversed(keys)]


def press(key, times=1):
    if times > 0:
        send(tap(KEYS[key]) * times)


def type_char(char):
    if char == "\n":
        return tap(KEYS["enter"])
    # an emoji is sent as two halves
    data = char.encode("utf-16-le", "replace")
    events = []
    for i in range(0, len(data), 2):
        code = int.from_bytes(data[i:i + 2], "little")
        for flags in (KEY_UNICODE, KEY_UNICODE | KEY_UP):
            events.append(Input(1, AnyInput(keyboard=KeyInput(0, code, flags))))
    return events


def type_text(text):
    events = []
    for char in text.replace("\r\n", "\n").replace("\r", "\n"):
        events += type_char(char)
    if events:
        send(events)


# sound

def guid(text):
    result = Guid()
    ole32.CLSIDFromString(text, byref(result))
    return result


ENUMERATOR_CLASS = guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
ENUMERATOR = guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
VOLUME = guid("{5CDF2C82-841E-4546-9722-0CF74078229A}")
METER = guid("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")


def call(thing, number, types, *args):
    # COM methods are called by their number in the interface
    return ctypes.WINFUNCTYPE(HRESULT, *types)(number, "method")(thing, *args)


def release(thing):
    if thing:
        ctypes.WINFUNCTYPE(DWORD)(2, "Release")(thing)


@contextmanager
def speaker(interface):
    # each request has its own thread and COM is started for each thread
    ole32.CoInitializeEx(None, 0)
    devices, device, control = c_void_p(), c_void_p(), c_void_p()
    try:
        ole32.CoCreateInstance(byref(ENUMERATOR_CLASS), None, 23, byref(ENUMERATOR), byref(devices))
        # GetDefaultAudioEndpoint for playing, then Activate
        call(devices, 4, [DWORD, DWORD, POINTER(c_void_p)], 0, 0, byref(device))
        call(device, 3, [POINTER(Guid), DWORD, c_void_p, POINTER(c_void_p)],
             byref(interface), 23, None, byref(control))
        yield control
    finally:
        for thing in (control, device, devices):
            release(thing)
        ole32.CoUninitialize()


def get_volume():
    level, muted = c_float(), BOOL()
    try:
        with speaker(VOLUME) as control:
            call(control, 9, [POINTER(c_float)], byref(level))
            call(control, 15, [POINTER(BOOL)], byref(muted))
    except OSError:
        return 0, False
    return round(level.value * 100), bool(muted.value)


def set_volume(percent):
    level = max(0, min(100, percent)) / 100
    with speaker(VOLUME) as control:
        call(control, 7, [c_float, c_void_p], level, None)


def set_muted(muted):
    with speaker(VOLUME) as control:
        call(control, 14, [BOOL, c_void_p], bool(muted), None)


def is_playing():
    # listens for half a second
    peak = c_float()
    with speaker(METER) as control:
        for _ in range(10):
            call(control, 3, [POINTER(c_float)], byref(peak))
            if peak.value > 0.0001:
                return True
            time.sleep(0.05)
    return False


def player(action):
    if action != "pause":
        send(tap(MEDIA[action]))
        return
    # the only key is play/pause, so it is pressed only if something is heard
    try:
        if is_playing():
            send(tap(MEDIA[action]))
    except OSError as e:
        # the laptop must go to sleep anyway
        print("cannot pause:", e)


def get_song():
    # Windows gives the title only through WinRT, which is not simple from ctypes
    return False, "", None


# windows

def class_name(window):
    text = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(window, text, 256)
    return text.value


def window_title(window):
    text = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(window, text, 256)
    return text.value.strip()


def program_name(window):
    number = DWORD()
    user32.GetWindowThreadProcessId(window, byref(number))
    process = kernel32.OpenProcess(0x1000, False, number)
    if not process:
        return ""
    path = ctypes.create_unicode_buffer(1024)
    size = DWORD(1024)
    ok = kernel32.QueryFullProcessImageNameW(process, 0, path, byref(size))
    kernel32.CloseHandle(process)
    return PureWindowsPath(path.value).stem if ok else ""


def nice_name(window):
    program = program_name(window)
    name = NAMES.get(program.lower()) or program
    if not name or name == "App":
        # Store apps share one program: "Photo - Photos" becomes "Photos"
        name = window_title(window).split(" - ")[-1].strip() or "Window"
    return name[0].upper() + name[1:]


def is_app(window):
    # the windows from Alt+Tab
    style = user32.GetWindowLongW(window, -20)
    owned = user32.GetWindow(window, 4) and not style & 0x40000
    # tool windows and windows that never get the focus
    if not user32.IsWindowVisible(window) or owned or style & 0x8000080:
        return False
    # Store apps in the background and other virtual desktops are "cloaked"
    cloaked = DWORD()
    dwmapi.DwmGetWindowAttribute(window, 14, byref(cloaked), sizeof(cloaked))
    return not cloaked.value and window_title(window) != "" and class_name(window) not in SHELL


def list_windows():
    found = []

    def add(window, _):
        found.append(window)
        return True

    user32.EnumWindows(WindowCallback(add), 0)
    return [window for window in found if is_app(window)]


def get_windows():
    # a dialog counts as the window that opened it
    front = user32.GetForegroundWindow()
    front = user32.GetAncestor(front, 3) if front else None
    # by handle, because the order on the screen always changes
    apps = sorted((nice_name(window), window) for window in list_windows())
    names = [name for name, _ in apps]
    current = ""
    windows = []
    for i, (name, window) in enumerate(apps):
        if names.count(name) > 1:
            name = f"{name} {names[:i].count(name) + 1}"
        if window == front:
            current = name
        windows.append({"id": hex(window), "name": name, "active": window == front})
    return current, windows


def bring_front(window):
    if user32.IsIconic(window):
        user32.ShowWindowAsync(window, 9)
        end = time.monotonic() + 0.5
        while user32.IsIconic(window) and time.monotonic() < end:
            time.sleep(0.01)
    # an open dialog blocks its main window
    window = user32.GetLastActivePopup(window) or window
    if user32.GetForegroundWindow() == window:
        return
    # Windows lets only the program with the last input change the front window
    send([mouse_event(0)])
    if not user32.SetForegroundWindow(window):
        raise OSError("Windows did not allow the window change")


def focus_window(address):
    window = int(address, 16)
    if window in list_windows():
        bring_front(window)


def swipe_workspace(way):
    send(tap(CTRL, WIN, KEYS["right" if way == "next" else "left"]))


# laptop

def lock_screen():
    check(user32.LockWorkStation())


def allow_suspend():
    token = HANDLE()
    # 0x28 = change and read the privileges
    check(advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x28, byref(token)))
    try:
        wanted = Privilege(count=1, attributes=2)
        check(advapi32.LookupPrivilegeValueW(None, "SeShutdownPrivilege", byref(wanted, Privilege.low.offset)))
        check(advapi32.AdjustTokenPrivileges(token, False, byref(wanted), 0, None, None))
    finally:
        kernel32.CloseHandle(token)


def suspend():
    allow_suspend()
    # the first 0 means sleep, not hibernate
    if not powrprof.SetSuspendState(0, 0, 0):
        # laptops with Modern Standby refuse; they sleep when the screen turns off
        check(user32.PostMessageW(0xFFFF, 0x112, 0xF170, 2))


def show_balloon(text):
    # the icon needs a window; -3 = a hidden one, only for messages
    window = user32.CreateWindowExW(0, "STATIC", "Remote", 0, 0, 0, 0, 0, -3, None, None, None)
    icon = NotifyIcon(size=sizeof(NotifyIcon), window=window, id=1, flags=0x16, info_flags=1,
                      icon=user32.LoadIconW(None, 32516), tip="Remote", title="Remote", info=text[:120])
    if shell32.Shell_NotifyIconW(0, byref(icon)):
        time.sleep(10)
        shell32.Shell_NotifyIconW(2, byref(icon))
    else:
        print(text)
    user32.DestroyWindow(window)


def notify(text):
    threading.Thread(target=show_balloon, args=(text,), daemon=True).start()
