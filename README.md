# wowlauncher

A small launcher for the World of Warcraft **1.12.1** client: pick a server
from a dropdown and press Play.

- **Server dropdown** with the realmlist address, realm, account, a website
  link, notes and a live status check of the login port.
- **Clear the cache on next launch**: deletes `WDB/` before the game starts,
  then unticks itself.
- **Servers…**: add, edit, duplicate and delete servers. Each has a name,
  realmlist address, login port, realm name, account, password, website and
  notes.
- **Game** tab: the game folder; on Linux, the Proton build, prefix and Steam
  folder, and whether to use `gamemoderun`.

## What Play does

1. Writes `realmlist.wtf` (`set realmlist <address>[:port]`).
2. In `WTF/Config.wtf`, sets `realmList`, `realmName` and `accountName` and
   leaves every other line as it was. A blank realm name or account removes
   that line, so one server's realm is never auto-selected on another.
3. Clears `WDB/` if asked.
4. Starts `WoW.exe`: through Proton (`proton run`, or `wine` when no Proton is
   set) on Linux, directly on Windows. Output goes to
   `~/.local/state/wowlauncher/launch.log`.

The first time it touches `realmlist.wtf` and `Config.wtf`, it keeps a copy
of each as `*.before-wowlauncher`.

## Passwords

The 1.12 client cannot fill in a password, so the launcher only keeps one to
**Copy password** to the clipboard (cleared again after 30 seconds). Passwords
are stored in the system keyring, never in the settings file. On Linux that is
libsecret via `secret-tool`, with the password on stdin. On Windows it is the
Credential Manager.

## Running

```bash
./run.sh                          # needs Python 3.10+ and PySide6
python3 -m unittest discover -s tests
```

Settings: `~/.config/wowlauncher/settings.json` (`%APPDATA%\wowlauncher` on
Windows).
