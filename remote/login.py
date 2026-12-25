import getpass
import hmac
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs

from remote import devices
from remote.connection import SAFE, send_status

PIN_FILE = "pin.txt"
MAX_TRIES = 5
WAIT = 300
# limit for all devices together
MAX_ALL = 20
HOUR = 3600

pin = ""
fails = {}
all_fails = []
all_end = 0
lock = threading.Lock()


def good_pin(text):
    return re.fullmatch("[0-9]{6}", text) is not None


def too_simple(text):
    # 111111, 123456, 654321
    return len(set(text)) == 1 or text in "01234567890" or text in "09876543210"


def ask_pin():
    while True:
        new = getpass.getpass("Choose a 6-digit PIN: ")
        if not good_pin(new):
            print("The PIN must have exactly 6 digits")
        elif too_simple(new):
            print("The PIN is too easy to guess")
        elif getpass.getpass("Type it again: ") != new:
            print("They do not match")
        else:
            return new


def save_pin(new):
    # the new file is private from the start and replaces the old one in one step
    temp = PIN_FILE + ".new"
    if os.path.lexists(temp):
        os.remove(temp)
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(new)
    os.replace(temp, PIN_FILE)


def load_pin():
    text = ""
    try:
        os.chmod(PIN_FILE, 0o600)
        with open(PIN_FILE, encoding="ascii", errors="replace") as f:
            text = f.read().strip()
    except OSError:
        pass
    if good_pin(text):
        return text

    if not sys.stdin.isatty():
        sys.exit("The PIN is missing or invalid: run python3 server.py once in a terminal")
    try:
        new = ask_pin()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nNo PIN chosen")
    save_pin(new)
    # a new PIN logs out all devices
    devices.clear()
    return new


def same(a, b):
    return hmac.compare_digest(a.encode(), b.encode())


def logged_in(headers, ip):
    for part in headers.get("cookie", "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == "token":
            return devices.known(value, ip)
    return False


def send_page(c, status, message=""):
    with open("web/login.html", encoding="utf-8") as f:
        body = f.read().replace("{message}", message)
    c.sendall(f"HTTP/1.1 {status}\r\nContent-Type: text/html; charset=utf-8\r\n{SAFE}\r\n{body}".encode())


def notify(text):
    try:
        subprocess.run(["notify-send", "Remote", text], timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        print(text)


def check_pin(ip, given):
    # check and count under the same lock, so parallel tries cannot pass the limit
    global all_end
    with lock:
        now = time.monotonic()
        if now < all_end:
            return "wait all", ""
        count, last = fails.get(ip, (0, 0))
        if count >= MAX_TRIES:
            if now - last < WAIT:
                return "wait", ""
            count = 0
        if same(given, pin):
            fails.pop(ip, None)
            return "ok", f"New login from {ip}"

        fails[ip] = (count + 1, now)
        all_fails[:] = [t for t in all_fails if now - t < HOUR] + [now]
        if len(all_fails) >= MAX_ALL:
            all_end = now + HOUR
            all_fails.clear()
            return "wrong", "Too many wrong PINs, login is off for an hour"
        if count + 1 == MAX_TRIES:
            return "wrong", f"Too many wrong PINs from {ip}"
        return "wrong", ""


def device_name(headers):
    agent = headers.get("user-agent", "")
    for name in ("iPhone", "iPad", "Android", "Macintosh", "Windows", "Linux"):
        if name in agent:
            return name
    return "Unknown"


def log_in(c, ip, headers, body):
    given = parse_qs(body.decode()).get("pin", [""])[0]
    result, news = check_pin(ip, given)
    if news:
        notify(news)

    if result == "wait all":
        send_page(c, "429 Too Many Requests", "Too many tries. Wait an hour.")
    elif result == "wait":
        send_page(c, "429 Too Many Requests", "Too many tries. Wait 5 minutes.")
    elif result == "wrong":
        send_page(c, "401 Unauthorized", "Wrong PIN.")
    else:
        let_in(c, ip, headers)


def let_in(c, ip, headers):
    token = secrets.token_urlsafe(32)
    devices.add(token, device_name(headers), ip)
    cookie = f"token={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={devices.MAX_AGE}"
    send_status(c, "303 See Other", "Location: /", f"Set-Cookie: {cookie}")


def start():
    global pin
    pin = load_pin()
