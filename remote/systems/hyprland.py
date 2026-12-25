import json
import os
import socket

from remote.tools import output_json, run

NAMES = {
    "kitty": "Terminal",
    "brave-browser": "Brave",
    "firefox": "Firefox",
    "com.microsoft.VSCode": "VS Code",
    "com.anthropic.Claude": "Claude",
}


def ask_socket(name):
    # the socket that hyprctl uses, without starting a program
    env = os.environ
    path = f"{env['XDG_RUNTIME_DIR']}/hypr/{env['HYPRLAND_INSTANCE_SIGNATURE']}/.socket.sock"
    data = b""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(1)
        s.connect(path)
        s.sendall(f"j/{name}".encode())
        while part := s.recv(8192):
            data += part
    return json.loads(data)


def ask(name):
    try:
        return ask_socket(name)
    except TimeoutError:
        # Hyprland is stuck, hyprctl would wait too
        return None
    except (KeyError, OSError, ValueError):
        return output_json("hyprctl", name, "-j")


def focus(target):
    # Hyprland takes the command as Lua text
    run("hyprctl", "dispatch", f"hl.dsp.focus({{ {target} }})")


def focus_window(address):
    focus(f'window = "address:{address}"')


def swipe_workspace(way):
    # like the 3-finger gesture in Hyprland: stays on the current monitor
    now = ask("activeworkspace")
    spaces = ask("workspaces")
    if not now or not spaces:
        return
    # special ones have no positive id
    spaces = [w for w in spaces if w.get("id", 0) > 0]
    here = [w["id"] for w in spaces if w["monitor"] == now["monitor"]]
    after = [n for n in here if n > now["id"]]
    before = [n for n in here if n < now["id"]]

    if way == "next" and after:
        focus(f"workspace = {min(after)}")
    elif way == "prev" and before:
        focus(f"workspace = {max(before)}")
    elif way == "next" and now["windows"] > 0:
        focus(f"workspace = {next_free(now['id'], spaces)}")


def next_free(number, spaces):
    # past the last one, a new workspace opens
    used = [w["id"] for w in spaces]
    number += 1
    while number in used:
        number += 1
    return number


def nice_name(win):
    cls = win.get("class", "")
    name = NAMES.get(cls) or cls.split(".")[-1] or "Window"
    return name[0].upper() + name[1:]


def number_names(clients):
    # two Firefox windows become "Firefox 1" and "Firefox 3", by workspace
    names = [nice_name(w) for w in clients]
    result = []
    for w, name in zip(clients, names):
        if names.count(name) > 1:
            name = f"{name} {w['workspace']['id']}"
        same = result.count(name)
        result.append(name)
        w["label"] = f"{name} ({same + 1})" if same else name


def get_windows():
    active = ask("activewindow") or {}
    clients = ask("clients") or []

    # special workspaces have no id
    clients = [w for w in clients if w["workspace"].get("id", 0) > 0]
    clients.sort(key=lambda w: w["workspace"]["id"])
    number_names(clients)

    current = nice_name(active) if active else ""
    windows = []
    for w in clients:
        is_active = w["address"] == active.get("address")
        if is_active:
            current = w["label"]
        windows.append({"id": w["address"], "name": w["label"], "active": is_active})
    return current, windows
