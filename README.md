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

## Who this is for

Players of private 1.12.1 realms who switch between servers, or who want one
button that sets the realmlist and starts the client (through Proton on
Linux). You need your own legally obtained 1.12.1 client; none is included.
Provided as is, with no warranty. It edits `realmlist.wtf` and
`WTF/Config.wtf` in your game folder (keeping a copy of each first) and can
delete the `WDB/` cache when you ask it to.

## What Play does

1. Writes `realmlist.wtf` (`set realmlist <address>[:port]`).
2. In `WTF/Config.wtf`, sets `realmList`, `realmName` and `accountName` and
   leaves every other line as it was. A blank realm name or account removes
   that line, so one server's realm is never auto-selected on another.
3. Clears `WDB/` if asked.
4. Starts `WoW.exe`: through Proton (`proton run`, or `wine` when no Proton is
   set) on Linux, directly on Windows. Output goes to
   `~/.local/state/wowlauncher/launch.log`, or `launch.log` next to
   `portable.json` in a portable copy.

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

## Designed to work together

These repositories are built and tested as one set:

| Repository | Role |
| --- | --- |
| [local-classic-wow-server](https://github.com/nzkritik/local-classic-wow-server) | The realm: SQL, config, tools, packaging; pins the next three as submodules |
| [mangos-classic](https://github.com/nzkritik/mangos-classic) (branch `custom`) | CMaNGOS Classic core with this realm's commits |
| [playerbots](https://github.com/nzkritik/playerbots) (branch `custom`) | CMaNGOS PlayerBots with this realm's commits |
| [cmangos/classic-db](https://github.com/cmangos/classic-db) | Stock world database, at the pinned commit |
| [wowadmin](https://github.com/nzkritik/wowadmin) | Server control panel; account export/import |
| [wowsite](https://github.com/nzkritik/wowsite) | Realm website: sign-up and account page |
| [wowlauncher](https://github.com/nzkritik/wowlauncher) | Client launcher |

The tested combination is the realm repository at a release tag, with the
core, PlayerBots and world-database commits that tag pins, and the latest
commit of wowadmin, wowsite and wowlauncher. Other combinations (upstream
CMaNGOS or PlayerBots, another branch, a different world-database revision,
older tools) may not compile, may fail the database updates, or may behave
differently. Mix them at your own risk.

wowlauncher itself works with any 1.12.1 realm; the list above is what it is
tested with as part of the Local Classic WoW set.

## Licence

MIT, see [LICENSE](LICENSE).

Not affiliated with or endorsed by Blizzard Entertainment, nor by any
emulator project. World of Warcraft is a trademark of Blizzard Entertainment.
No Blizzard data is included.
