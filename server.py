import getpass
import hmac
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, unquote

PASS_FILE = "password.txt"
MAX_TRIES = 5
WAIT = 60

tokens = []
fails = {}
lock = threading.Lock()


def load_password():
    if not os.path.exists(PASS_FILE):
        if not sys.stdin.isatty():
            sys.exit("Lipsește parola: rulează o dată python3 server.py într-un terminal")
        new = getpass.getpass("Alege o parolă (minim 8 caractere): ")
        if len(new) < 8:
            sys.exit("Parola e prea scurtă")
        fd = os.open(PASS_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(new)

    os.chmod(PASS_FILE, 0o600)
    with open(PASS_FILE, encoding="utf-8") as f:
        text = f.read().strip()
    if not text:
        sys.exit("Fișierul cu parola e gol")
    return text


def same(a, b):
    return hmac.compare_digest(a.encode(), b.encode())


def read_request(c):
    data = b""
    while b"\r\n\r\n" not in data:
        part = c.recv(4096)
        if not part or len(data) > 16384:
            return None
        data += part

    head, body = data.split(b"\r\n\r\n", 1)
    lines = head.decode("latin-1").split("\r\n")
    method, path, _ = lines[0].split()
    headers = {}
    for line in lines[1:]:
        name, _, value = line.partition(":")
        headers[name.lower()] = value.strip()

    size = int(headers.get("content-length", 0))
    if size < 0 or size > 4096:
        return None
    while len(body) < size:
        part = c.recv(4096)
        if not part:
            return None
        body += part
    return method, path, headers, body[:size]


def logged_in(headers):
    for part in headers.get("cookie", "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == "token":
            return any(same(value, t) for t in tokens)
    return False


def send_login(c, status, message=""):
    with open("login.html", encoding="utf-8") as f:
        body = f.read().replace("{message}", message)
    c.sendall(f"HTTP/1.1 {status}\r\nContent-Type: text/html; charset=utf-8\r\n\r\n{body}".encode())


def login(c, ip, body):
    given = parse_qs(body.decode()).get("password", [""])[0]

    with lock:
        count, last = fails.get(ip, (0, 0))
        if count >= MAX_TRIES and time.monotonic() - last < WAIT:
            ok = None
        elif same(given, password):
            ok = True
            fails.pop(ip, None)
        else:
            ok = False
            if count >= MAX_TRIES:
                count = 0
            fails[ip] = (count + 1, time.monotonic())

    if ok is None:
        send_login(c, "429 Too Many Requests", "Too many tries. Wait a minute.")
    elif not ok:
        send_login(c, "401 Unauthorized", "Wrong password.")
    else:
        token = secrets.token_urlsafe(32)
        tokens.append(token)
        cookie = f"token={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=2592000"
        c.sendall(f"HTTP/1.1 303 See Other\r\nLocation: /\r\nSet-Cookie: {cookie}\r\n\r\n".encode())


def toggle_mute():
    # wpctl afișează "Volume: 0.10 [MUTED]"
    out = subprocess.run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], capture_output=True, text=True).stdout
    muted = "[MUTED]" in out
    silent = "0.00" in out

    if muted or silent:
        subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"])
        if silent:
            subprocess.run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "20%"])
    else:
        subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1"])


def move(query, wheel=False):
    try:
        params = dict(p.split("=") for p in query.split("&"))
        dx = int(params["dx"])
        dy = int(params["dy"])
    except (KeyError, ValueError):
        return

    cmd = ["ydotool", "mousemove", "-x", str(dx), "-y", str(dy)]
    if wheel:
        cmd.append("-w")
    subprocess.run(cmd)


def type_text(text):
    if text.isascii():
        subprocess.run(["ydotool", "type", "-d", "10", "-H", "10", "-e", "0", "--", text])
    else:
        # ydotool nu știe diacritice; pauza lasă aplicația să vadă tastatura wtype
        subprocess.run(["wtype", "-s", "100", "-d", "10", "--", text])


def backspace(query):
    if not query.isdecimal():
        return
    n = min(int(query), 200)
    subprocess.run(["ydotool", "key", "-d", "10"] + ["14:1", "14:0"] * n)


def handle(c, ip):
    req = read_request(c)
    if not req:
        return

    method, path, headers, data = req
    parts = path.split("?")
    path = parts[0]
    query = parts[1] if len(parts) > 1 else ""
    print(path)

    if path == "/login":
        if method == "POST":
            login(c, ip, data)
        else:
            send_login(c, "200 OK")
        return

    # fără cookie merge doar stilul paginii de login
    if path != "/style.css" and not logged_in(headers):
        if path == "/":
            c.sendall(b"HTTP/1.1 303 See Other\r\nLocation: /login\r\n\r\n")
        else:
            c.sendall(b"HTTP/1.1 401 Unauthorized\r\n\r\n")
        return

    match path:
        case "/up":
            subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"])
            subprocess.run(["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "5%+"])
        case "/down":
            subprocess.run(["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "5%-"])
        case "/mute":
            toggle_mute()
        case "/play-pause":
            subprocess.run(["playerctl", "play-pause"])
        case "/previous":
            subprocess.run(["playerctl", "previous"])
        case "/next":
            subprocess.run(["playerctl", "next"])
        case "/move":
            move(query)
        case "/scroll":
            move(query, wheel=True)
        case "/click":
            subprocess.run(["ydotool", "click", "0xC0"])
        case "/right":
            subprocess.run(["ydotool", "click", "0xC1"])
        case "/middle":
            subprocess.run(["ydotool", "click", "0xC2"])
        case "/back":
            subprocess.run(["ydotool", "click", "0xC3"])
        case "/forward":
            subprocess.run(["ydotool", "click", "0xC4"])
        case "/type":
            type_text(unquote(query))
        case "/backspace":
            backspace(query)
        case "/enter":
            subprocess.run(["ydotool", "key", "28:1", "28:0"])
        case "/lock":
            # hypridle pornește locker-ul, ca la SUPER+L
            subprocess.run(["loginctl", "lock-session"])

    file = ""
    ctype = ""

    if path == "/":
        file = "index.html"
        ctype = "text/html"

    if path == "/style.css":
        file = "style.css"
        ctype = "text/css"

    if path == "/script.js":
        file = "script.js"
        ctype = "text/javascript"

    # comenzile nu au fișier de trimis
    if not file:
        c.sendall(b"HTTP/1.1 204 No Content\r\n\r\n")
        return

    with open(file, encoding="utf-8") as f:
        body = f.read()

    res = f"HTTP/1.1 200 OK\r\nContent-Type: {ctype}; charset=utf-8\r\n\r\n" + body
    c.sendall(res.encode())


def client(c, ip):
    c.settimeout(10)
    try:
        handle(c, ip)
    except (ValueError, OSError) as e:
        print("cerere greșită:", e)
    finally:
        c.close()


password = load_password()

s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("0.0.0.0", 1234))
s.listen()

try:
    while True:
        c, adr = s.accept()
        print(adr)
        threading.Thread(target=client, args=(c, adr[0]), daemon=True).start()
except KeyboardInterrupt:
    s.close()
