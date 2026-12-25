# How it works

`server.py` listens on port 1234 with a plain socket and handles each connection in its own thread. It reads the HTTP request, checks the login, and either sends a file or runs a command.

The PIN is sent once, with POST. The server answers with a random token in an `HttpOnly`, `SameSite=Strict` cookie, and every command needs that cookie. Only private network addresses are accepted.

Wrong PINs are limited in two ways:

- After 5 wrong tries, that device has to wait 5 minutes.
- After 20 wrong tries within an hour, from all devices together, nobody can log in for the next hour, not even with the right PIN. Devices that are already logged in keep working.

The laptop shows a notification for every new login and when one of these limits is reached. Restarting the server clears the limits.

The phone stays logged in, also after a restart. Known devices are kept in `devices.db` (SQLite), with only a hash of each token. A device is forgotten after a year, or after 90 days without use. Choosing a new PIN logs all of them out. To see them, or to remove one by its number:

```
python3 server.py devices
python3 server.py forget 1
```

On Linux, these programs do the work. Windows and macOS use their own system functions instead.

| Action | Tool |
| --- | --- |
| Mouse, scroll, keys, plain text | `ydotool`, through `ydotoold` |
| Text with non-ASCII characters | `wtype` |
| Volume and mute | `wpctl` |
| Play, pause, next, previous, title | `playerctl` |
| Window list, focus, workspaces | `hyprctl` |
| Lock | `loginctl` and hypridle |
| Sleep timer | `playerctl` pauses, `systemctl suspend` |

## Files

- `server.py`: starts the server and accepts connections
- `remote/`: the rest of the server
  - `routes.py`: decides what each request does
  - `connection.py`: reads requests and sends files
  - `https.py`: makes and loads the certificate
  - `name.py`: answers for `remote.local`
  - `login.py`: the PIN, the limit on wrong tries and the login cookie
  - `devices.py`: the devices that stay logged in
  - `mouse.py`, `sound.py`, `power.py`: the parts that are the same on every system
  - `systems/`: one file for each system, all with the same functions
  - `tools.py`: helpers for running programs and timers
- `web/`: the page, the login page and their icons
- `remote.service`: the systemd user service
- `pin.txt`, `devices.db`, `certs/`: private files made by the server, never commit them

## Limitations

- Without the certificate it uses plain HTTP. Someone intercepting the wifi traffic can read the PIN, the cookie and everything you type. Use it only on a network you trust, never open the port to the internet, and never type real passwords with it. Choose a PIN you do not use anywhere else.
- A 6-digit PIN is weaker than a long password: there are only a million of them. It relies on the limits above, which allow at most 20 wrong tries in an hour. Someone on the same wifi can also use up those tries on purpose and keep you from logging in for a while.
- When the server restarts, a running sleep timer is cancelled.
- Anyone holding the unlocked phone can use the remote, because it stays logged in.
- The phone can lock the laptop but not unlock it.
- The phone cannot wake the laptop from sleep.
- On Hyprland it needs a Lua config.
- Non-ASCII text goes through `wtype`, which some apps may handle differently from normal typing.
