import json
import subprocess
import threading


def run(*cmd):
    subprocess.run(cmd)


def output(*cmd):
    # empty text if the program is missing, fails or hangs
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=1)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return ""
    return res.stdout if res.returncode == 0 else ""


def output_json(*cmd):
    try:
        return json.loads(output(*cmd))
    except ValueError:
        return None


def start_timer(seconds, func):
    timer = threading.Timer(seconds, func)
    timer.daemon = True
    timer.start()
    return timer
