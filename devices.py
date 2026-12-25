import hashlib
import os
import sqlite3
import threading
import time

DB_FILE = "devices.db"
MAX_AGE = 365 * 86400
MAX_IDLE = 90 * 86400

lock = threading.Lock()


def hash_token(token):
    # în bază stă doar hash-ul, tokenul adevărat e numai pe telefon
    return hashlib.sha256(token.encode()).hexdigest()


def open_db():
    os.close(os.open(DB_FILE, os.O_WRONLY | os.O_CREAT, 0o600))
    os.chmod(DB_FILE, 0o600)
    db = sqlite3.connect(DB_FILE, check_same_thread=False)
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS devices (
            id INTEGER PRIMARY KEY,
            token TEXT UNIQUE,
            name TEXT,
            ip TEXT,
            created INTEGER,
            seen INTEGER)""")
        now = int(time.time())
        db.execute("DELETE FROM devices WHERE created < ? OR seen < ?", (now - MAX_AGE, now - MAX_IDLE))
    return db


def add(db, token, name, ip):
    now = int(time.time())
    with lock, db:
        db.execute("INSERT INTO devices (token, name, ip, created, seen) VALUES (?, ?, ?, ?, ?)",
                   (hash_token(token), name, ip, now, now))


def known(db, token, ip):
    now = int(time.time())
    with lock, db:
        row = db.execute("SELECT id, seen, ip FROM devices WHERE token = ? AND created > ? AND seen > ?",
                         (hash_token(token), now - MAX_AGE, now - MAX_IDLE)).fetchone()
        # nu scrie pe disc la fiecare mișcare
        if row and (now - row[1] > 3600 or row[2] != ip):
            db.execute("UPDATE devices SET seen = ?, ip = ? WHERE id = ?", (now, ip, row[0]))
    return row is not None


def clear(db):
    with lock, db:
        db.execute("DELETE FROM devices")


def forget(db, number):
    with lock, db:
        return db.execute("DELETE FROM devices WHERE id = ?", (number,)).rowcount > 0


def show(db):
    rows = db.execute("SELECT id, name, ip, created, seen FROM devices ORDER BY id").fetchall()
    if not rows:
        print("Niciun dispozitiv conectat")
    for number, name, ip, created, seen in rows:
        first = time.strftime("%d.%m.%Y %H:%M", time.localtime(created))
        last = time.strftime("%d.%m.%Y %H:%M", time.localtime(seen))
        print(f"{number}  {name}  {ip}  conectat {first}  văzut {last}")
