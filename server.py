import getpass
import hmac
import ipaddress
import json
import math
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, unquote

import devices

PIN_FILE = "pin.txt"
MAX_TRIES = 5
WAIT = 300
# limită pentru toate dispozitivele la un loc
MAX_ALL = 20
HOUR = 3600
MAX_CLIENTS = 40

# pagina încarcă doar fișierele ei și nu poate fi pusă în alt site
SAFE = (
    "Content-Security-Policy: default-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'\r\n"
    "X-Content-Type-Options: nosniff\r\n"
    "Referrer-Policy: no-referrer\r\n"
)
HOLD = 5
MINUTE = 60

FILES = {
    "/": ("web/index.html", "text/html; charset=utf-8"),
    "/script.js": ("web/script.js", "text/javascript; charset=utf-8"),
    "/trail.js": ("web/trail.js", "text/javascript; charset=utf-8"),
    "/style.css": ("web/style.css", "text/css; charset=utf-8"),
    "/login.css": ("web/login.css", "text/css; charset=utf-8"),
    "/login.js": ("web/login.js", "text/javascript; charset=utf-8"),
    "/noise.png": ("web/noise.png", "image/png"),
    "/manifest.json": ("web/manifest.json", "application/manifest+json"),
    "/icon.png": ("web/icon.png", "image/png"),
}
PUBLIC = ("/style.css", "/login.css", "/login.js", "/noise.png", "/manifest.json", "/icon.png")
QUIET = ("/state", "/move", "/scroll")

NAMES = {
    "kitty": "Terminal",
    "brave-browser": "Brave",
    "firefox": "Firefox",
    "com.microsoft.VSCode": "VS Code",
    "com.anthropic.Claude": "Claude",
}

# systemd pornește serverul din alt folder
os.chdir(os.path.dirname(os.path.abspath(__file__)))

slots = threading.Semaphore(MAX_CLIENTS)
fails = {}
all_fails = []
all_end = 0
lock = threading.Lock()

held = False
last_move = 0
grab_lock = threading.Lock()

sleep_timer = None
sleep_end = 0
sleep_lock = threading.Lock()


def good_pin(text):
    return re.fullmatch("[0-9]{6}", text) is not None


def too_simple(text):
    # 111111, 123456, 654321
    return len(set(text)) == 1 or text in "01234567890" or text in "09876543210"


def ask_pin():
    while True:
        new = getpass.getpass("Alege un PIN de 6 cifre: ")
        if not good_pin(new):
            print("PIN-ul trebuie să aibă exact 6 cifre")
        elif too_simple(new):
            print("PIN-ul e prea ușor de ghicit")
        elif getpass.getpass("Scrie-l încă o dată: ") != new:
            print("Nu sunt la fel")
        else:
            return new


def save_pin(new):
    # fișierul nou e privat de la început și îl înlocuiește pe cel vechi dintr-o dată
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
        sys.exit("Lipsește PIN-ul sau e greșit: rulează o dată python3 server.py într-un terminal")
    try:
        new = ask_pin()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nNu ai ales un PIN")
    save_pin(new)
    # un PIN nou deconectează toate dispozitivele
    devices.clear(db)
    return new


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


def logged_in(headers, ip):
    for part in headers.get("cookie", "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == "token":
            return devices.known(db, value, ip)
    return False


def send_login(c, status, message=""):
    with open("web/login.html", encoding="utf-8") as f:
        body = f.read().replace("{message}", message)
    c.sendall(f"HTTP/1.1 {status}\r\nContent-Type: text/html; charset=utf-8\r\n{SAFE}\r\n{body}".encode())


def notify(text):
    try:
        subprocess.run(["notify-send", "Telecomanda", text], timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        print(text)


def check_pin(ip, given):
    # verifică și numără sub același lock, ca încercările paralele să nu treacă de limită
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
            return "ok", f"Login nou de pe {ip}"

        fails[ip] = (count + 1, now)
        all_fails[:] = [t for t in all_fails if now - t < HOUR] + [now]
        if len(all_fails) >= MAX_ALL:
            all_end = now + HOUR
            all_fails.clear()
            return "wrong", "Prea multe PIN-uri greșite, loginul e oprit o oră"
        if count + 1 == MAX_TRIES:
            return "wrong", f"Prea multe PIN-uri greșite de pe {ip}"
        return "wrong", ""


def device_name(headers):
    agent = headers.get("user-agent", "")
    for name in ("iPhone", "iPad", "Android", "Macintosh", "Windows", "Linux"):
        if name in agent:
            return name
    return "Necunoscut"


def login(c, ip, headers, body):
    given = parse_qs(body.decode()).get("pin", [""])[0]
    result, news = check_pin(ip, given)
    if news:
        notify(news)

    if result == "wait all":
        send_login(c, "429 Too Many Requests", "Too many tries. Wait an hour.")
    elif result == "wait":
        send_login(c, "429 Too Many Requests", "Too many tries. Wait 5 minutes.")
    elif result == "wrong":
        send_login(c, "401 Unauthorized", "Wrong PIN.")
    else:
        token = secrets.token_urlsafe(32)
        devices.add(db, token, device_name(headers), ip)
        cookie = f"token={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={devices.MAX_AGE}"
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


def start_timer(seconds, func):
    timer = threading.Timer(seconds, func)
    timer.daemon = True
    timer.start()
    return timer


def grab():
    global held, last_move
    with grab_lock:
        last_move = time.monotonic()
        if held:
            return
        held = True
        start_timer(HOLD, check_grab)
        subprocess.run(["ydotool", "key", "125:1"])
        subprocess.run(["ydotool", "click", "0x40"])


def release():
    global held
    if held:
        held = False
        subprocess.run(["ydotool", "click", "0x80"])
        subprocess.run(["ydotool", "key", "125:0"])


def drop():
    with grab_lock:
        release()


def check_grab():
    # dacă telefonul dispare, SUPER nu rămâne apăsat
    with grab_lock:
        left = last_move + HOLD - time.monotonic()
        if held and left > 0:
            start_timer(left, check_grab)
        else:
            release()


def set_volume(query):
    if re.fullmatch("[0-9]{1,3}", query) and int(query) <= 100:
        subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"])
        subprocess.run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{int(query)}%"])


def focus(target):
    # Hyprland primește comanda ca text Lua
    subprocess.run(["hyprctl", "dispatch", f"hl.dsp.focus({{ {target} }})"])


def swipe_workspace(way):
    # ca gestul cu 3 degete din Hyprland: rămâne pe ecranul curent
    now = output_json(["hyprctl", "activeworkspace", "-j"])
    spaces = output_json(["hyprctl", "workspaces", "-j"])
    if not now or not spaces:
        return
    # cele speciale nu au un id pozitiv
    spaces = [w for w in spaces if w.get("id", 0) > 0]
    here = [w["id"] for w in spaces if w["monitor"] == now["monitor"]]
    after = [n for n in here if n > now["id"]]
    before = [n for n in here if n < now["id"]]

    if way == "next" and after:
        focus(f"workspace = {min(after)}")
    elif way == "prev" and before:
        focus(f"workspace = {max(before)}")
    elif way == "next" and now["windows"] > 0:
        # la capăt se deschide unul nou
        new = now["id"] + 1
        while new in [w["id"] for w in spaces]:
            new += 1
        focus(f"workspace = {new}")


def set_sleep(query):
    global sleep_timer, sleep_end
    if query not in ("0", "15", "30", "60"):
        return
    with sleep_lock:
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
    with sleep_lock:
        # timerul a fost anulat sau înlocuit chiar acum
        if not sleep_end or time.monotonic() < sleep_end:
            return
        sleep_timer = None
        sleep_end = 0
    output(["playerctl", "pause"])
    subprocess.run(["systemctl", "suspend"])


def output(cmd):
    # text gol dacă programul lipsește, dă eroare sau se blochează
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=1)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return ""
    return res.stdout if res.returncode == 0 else ""


def output_json(cmd):
    try:
        return json.loads(output(cmd))
    except ValueError:
        return None


def nice_name(win):
    cls = win.get("class", "")
    name = NAMES.get(cls) or cls.split(".")[-1] or "Window"
    return name[0].upper() + name[1:]


def get_windows():
    active = output_json(["hyprctl", "activewindow", "-j"]) or {}
    clients = output_json(["hyprctl", "clients", "-j"]) or []

    # workspace-urile speciale nu au id
    clients = [w for w in clients if w["workspace"].get("id", 0) > 0]
    clients.sort(key=lambda w: w["workspace"]["id"])

    current = nice_name(active) if active else ""
    names = [nice_name(w) for w in clients]
    windows = []
    used = {}
    for w, name in zip(clients, names):
        if names.count(name) > 1:
            name = f"{name} {w['workspace']['id']}"
            used[name] = used.get(name, 0) + 1
            if used[name] > 1:
                name += f" ({used[name]})"
        is_active = w["address"] == active.get("address")
        if is_active:
            current = name
        windows.append({"id": w["address"], "name": name, "active": is_active})
    return current, windows


def get_state():
    window, windows = get_windows()

    out = output(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    number = re.search(r"\d+\.\d+", out)
    volume = round(float(number[0]) * 100) if number else 0

    text = "{{status}}\n{{position}}\n{{mpris:length}}\n{{title}}"
    info = output(["playerctl", "metadata", "--format", text]).split("\n", 3)
    status, position, length, title = info if len(info) == 4 else ("", "", "", "")
    left = None
    if position.isdecimal() and length.isdecimal() and int(length) > 0:
        left = max(0, int(length) - int(position)) // 1000000
        # transmisiunile live au o durată uriașă
        if left > 86400:
            left = None

    end = sleep_end
    minutes = math.ceil((end - time.monotonic()) / MINUTE) if end else 0
    return {
        "window": window,
        "windows": windows,
        "volume": volume,
        "muted": "[MUTED]" in out,
        "playing": status == "Playing",
        "title": title.strip(),
        "left": left,
        "sleep": max(0, minutes),
    }


def send_body(c, ctype, body):
    head = f"HTTP/1.1 200 OK\r\nContent-Type: {ctype}\r\nContent-Length: {len(body)}\r\n{SAFE}"
    if ctype == "application/json":
        head += "Cache-Control: no-store\r\n"
    c.sendall(head.encode() + b"\r\n" + body)


def send_file(c, path):
    name, ctype = FILES[path]
    try:
        with open(name, "rb") as f:
            body = f.read()
    except OSError:
        c.sendall(b"HTTP/1.1 404 Not Found\r\n\r\n")
        return
    send_body(c, ctype, body)


def handle(c, ip):
    global last_move
    req = read_request(c)
    if not req:
        return

    method, path, headers, data = req
    parts = path.split("?")
    path = parts[0]
    query = parts[1] if len(parts) > 1 else ""
    if path not in QUIET:
        print(ip, path)

    if path == "/login":
        if method == "POST":
            login(c, ip, headers, data)
        else:
            send_login(c, "200 OK")
        return

    # fără cookie merg doar fișierele publice
    if path not in PUBLIC and not logged_in(headers, ip):
        if path == "/":
            c.sendall(b"HTTP/1.1 303 See Other\r\nLocation: /login\r\n\r\n")
        else:
            c.sendall(b"HTTP/1.1 401 Unauthorized\r\n\r\n")
        return

    if path in FILES:
        send_file(c, path)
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
            last_move = time.monotonic()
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
        case "/volume":
            set_volume(query)
        case "/window":
            if re.fullmatch("0x[0-9a-fA-F]{1,16}", query):
                focus(f'window = "address:{query}"')
        case "/workspace":
            swipe_workspace(query)
        case "/grab":
            grab()
        case "/drop":
            drop()
        case "/slide-next":
            subprocess.run(["ydotool", "key", "106:1", "106:0"])
        case "/slide-prev":
            subprocess.run(["ydotool", "key", "105:1", "105:0"])
        case "/sleep":
            set_sleep(query)
        case "/state":
            send_body(c, "application/json", json.dumps(get_state()).encode())
            return

    c.sendall(b"HTTP/1.1 204 No Content\r\n\r\n")


def client(c, ip):
    c.settimeout(10)
    try:
        handle(c, ip)
    except (ValueError, OSError) as e:
        print("cerere greșită:", e)
    finally:
        c.close()
        slots.release()


db = devices.open_db()

if sys.argv[1:] == ["devices"]:
    devices.show(db)
    sys.exit()
if len(sys.argv) == 3 and sys.argv[1] == "forget" and sys.argv[2].isdecimal():
    print("Dispozitiv șters" if devices.forget(db, int(sys.argv[2])) else "Nu există")
    sys.exit()
if len(sys.argv) > 1:
    sys.exit("Folosire: python3 server.py [devices | forget NUMĂR]")

pin = load_pin()

s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("0.0.0.0", 1234))
s.listen()

# systemd oprește cu SIGTERM; îl tratăm ca pe Ctrl+C
signal.signal(signal.SIGTERM, signal.default_int_handler)

try:
    while True:
        c, adr = s.accept()
        # doar rețeaua locală și un număr limitat de conexiuni
        if not ipaddress.ip_address(adr[0]).is_private or not slots.acquire(blocking=False):
            c.close()
            continue
        threading.Thread(target=client, args=(c, adr[0]), daemon=True).start()
except KeyboardInterrupt:
    pass
finally:
    s.close()
    drop()
