import json
import re
from urllib.parse import unquote

from remote import https, login, mouse, name, power, sound
from remote.connection import FILES, read_request, send_body, send_file, send_html, send_status
from remote.systems import system

# work without login
PUBLIC = (
    "/style.css", "/login.css", "/login.js", "/stars.css", "/stars.js",
    "/noise.png", "/manifest.json", "/icon.png",
)
# very frequent, not printed
QUIET = ("/state", "/move", "/scroll")


# what plain http can get when the server has a certificate
SETUP = ("/setup.css", "/ca.cer", "/icon.png")


def handle(c, ip):
    # returns False when the connection has to close
    req = read_request(c)
    if not req:
        return False
    method, url, headers, body = req
    parts = url.split("?")
    path = parts[0]
    query = parts[1] if len(parts) > 1 else ""
    if path not in QUIET:
        print(ip, path)

    if https.context and not https.is_secure(c):
        send_setup(c, path)
    elif path == "/login":
        if method == "POST":
            login.log_in(c, ip, headers, body)
        else:
            login.send_page(c, "200 OK")
    elif path not in PUBLIC and not login.logged_in(headers, ip):
        refuse(c, path)
    elif path in FILES:
        send_file(c, path)
    elif path == "/state":
        send_body(c, "application/json", json.dumps(get_state()).encode())
    else:
        run_command(path, query)
        send_status(c, "204 No Content")
    return headers.get("connection", "").lower() != "close"


def send_setup(c, path):
    if path in SETUP:
        send_file(c, path)
    else:
        port = c.getsockname()[1]
        send_html(c, "web/setup.html", address=f"{name.NAME}:{port}")


def refuse(c, path):
    if path == "/":
        send_status(c, "303 See Other", "Location: /login")
    else:
        send_status(c, "401 Unauthorized")


def run_command(path, query):
    match path:
        # mouse
        case "/move":
            mouse.move(query)
        case "/scroll":
            mouse.scroll(query)
        case "/click":
            system.click("left")
        case "/right" | "/middle" | "/back" | "/forward":
            system.click(path[1:])
        case "/grab":
            mouse.grab()
        case "/drop":
            mouse.drop()

        # keyboard and slides
        case "/type":
            system.type_text(unquote(query))
        case "/backspace":
            if query.isdecimal():
                system.press("backspace", min(int(query), 200))
        case "/enter":
            system.press("enter")
        case "/slide-next":
            system.press("right")
        case "/slide-prev":
            system.press("left")

        # sound
        case "/up":
            sound.change_volume(5)
        case "/down":
            sound.change_volume(-5)
        case "/mute":
            sound.toggle_mute()
        case "/volume":
            sound.set_volume(query)
        case "/play-pause" | "/previous" | "/next":
            system.player(path[1:])

        # windows and laptop
        case "/window":
            if re.fullmatch("0x[0-9a-fA-F]{1,16}", query):
                system.focus_window(query)
        case "/workspace":
            if query in ("next", "prev"):
                system.swipe_workspace(query)
        case "/lock":
            system.lock_screen()
        case "/sleep":
            power.set_sleep(query)


def get_state():
    window, all_windows = system.get_windows()
    volume, muted = system.get_volume()
    playing, title, left = sound.get_song()
    return {
        "window": window,
        "windows": all_windows,
        "volume": volume,
        "muted": muted,
        "playing": playing,
        "title": title,
        "left": left,
        "sleep": power.minutes_left(),
    }
