# Remote

Control an Arch + Hyprland laptop from the phone, in the browser, over wifi. The phone becomes a touchpad, a keyboard, a media and volume remote and a slide clicker. It can also switch windows, lock the screen and put the laptop to sleep after a timer.

The server is written in Python and uses only the standard library. The page is plain HTML, CSS and JavaScript.

## Requirements

```
sudo pacman -S --needed python ydotool wtype playerctl wireplumber hyprland hypridle hyprlock
```

- Hyprland must use a Lua config, because the server sends it Lua dispatchers.
- hyprlock can be replaced with another locker. The lock button runs `loginctl lock-session`, and hypridle then starts the program set as `lock_cmd` in `~/.config/hypr/hypridle.conf`. hypridle has to be running.
- The service below needs `graphical-session.target`, which is active when Hyprland is started through uwsm.

## Install

1. Get the code:

   ```
   git clone https://github.com/vgdaniel-17/RemoteControl ~/Code/Retele/RemoteControl
   cd ~/Code/Retele/RemoteControl
   ```

   If you use another folder, change `WorkingDirectory` in `remote.service`.

2. Let ydotoold use `/dev/uinput`, the device it creates its virtual mouse and keyboard with. The Arch package installs a udev rule that gives the `input` group access to it, so your user has to be in that group:

   ```
   sudo usermod -aG input $USER
   ```

   Reboot, then check with `id -nG` that `input` is listed. Programs run by a user in this group can also read all keyboards and mice.

3. Start ydotoold. The package already has a user service for it:

   ```
   systemctl --user enable --now ydotool.service
   ```

4. Run the server once in a terminal and choose a 6-digit PIN:

   ```
   python3 server.py
   ```

   It asks for the PIN twice and refuses very simple ones, such as 111111 or 123456. The PIN is saved in `pin.txt`, which only your user can read and git ignores. Try the page on the phone, then stop the server with Ctrl+C.

5. Start it automatically with the desktop:

   ```
   mkdir -p ~/.config/systemd/user
   cp remote.service ~/.config/systemd/user/
   systemctl --user daemon-reload
   systemctl --user enable --now remote.service
   ```

   See its state and messages with:

   ```
   systemctl --user status remote.service
   journalctl --user -u remote.service -f
   ```

   After changing the Python code, run `systemctl --user restart remote.service`.

Do not run the server with sudo.

## Open it on the phone

1. Connect the phone to the same wifi as the laptop.
2. Find the laptop's address with `ip -brief -4 addr`, on the wifi line (usually `wlan0` or `wlp...`).
3. Open `http://LAPTOP_IP:1234` and log in with the PIN.

If the page does not load and you have a firewall, allow TCP port 1234 from your local network. Some guest networks block devices from reaching each other. The router may give the laptop a new address later; reserving one in the router's settings avoids that.

### Add to Home Screen on iPhone

In Safari, tap Share, then Add to Home Screen. The page then opens full screen, with its own icon. The Home Screen app has its own cookies, so you log in once more there.

## Gestures

| On the touchpad | On the laptop |
| --- | --- |
| Move one finger | Move the cursor |
| Tap | Click |
| Tap with two fingers | Right click |
| Tap with three fingers | Middle click |
| Two fingers up or down | Scroll |
| Two fingers left or right | Browser back or forward |
| Three fingers left or right | Change workspace on the current monitor, with a new one at the end |
| Hold, then drag | Move the window under the cursor |

## Keyboard

Tap the keyboard button to open the phone's keyboard. There is no separate screen for writing: every letter goes to the laptop as you type it, into the window that has focus there.

## How it works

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
  - `login.py`: the PIN, the limit on wrong tries and the login cookie
  - `devices.py`: the devices that stay logged in
  - `mouse.py`, `keyboard.py`, `sound.py`, `windows.py`, `power.py`: control the laptop
  - `tools.py`: helpers for running programs and timers
- `web/`: the page, the login page and their icons
- `remote.service`: the systemd user service
- `pin.txt`, `devices.db`: created on the first run, never commit them

## Change the PIN

Delete the file and start the server from a terminal, so it can ask for a new one:

```
systemctl --user stop remote.service
rm pin.txt
python3 server.py
```

Then press Ctrl+C and run `systemctl --user start remote.service`.

## Limitations

- It uses plain HTTP. Someone intercepting the wifi traffic can read the PIN, the cookie and everything you type. Use it only on a network you trust, never open the port to the internet, and never type real passwords with it. Choose a PIN you do not use anywhere else.
- A 6-digit PIN is weaker than a long password: there are only a million of them. It relies on the limits above, which allow at most 20 wrong tries in an hour. Someone on the same wifi can also use up those tries on purpose and keep you from logging in for a while.
- When the server restarts, a running sleep timer is cancelled.
- Anyone holding the unlocked phone can use the remote, because it stays logged in.
- The phone can lock the laptop but not unlock it.
- The phone cannot wake the laptop from sleep.
- It is made for Hyprland with a Lua config. Window and workspace control will not work on other desktops.
- Non-ASCII text goes through `wtype`, which some apps may handle differently from normal typing.
