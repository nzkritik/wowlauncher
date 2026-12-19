"""The launcher's own settings: the client to start and the server list.

Stored as JSON in the user config directory. Passwords are never in this file;
they live in the system keyring (see credstore.py), keyed by server id.

Portable mode: when a portable.json sits next to the launcher (the frozen
executable's folder, or the folder holding the wowlauncher package), the
settings live in that folder instead, and a relative game_dir is resolved
against it, so a repack can be unzipped anywhere. portable.json holds the
defaults for a first run, in the same shape as settings.json.
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

WINDOWS = os.name == "nt"


def launcher_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def portable_dir() -> Path | None:
    d = launcher_dir()
    return d if (d / "portable.json").is_file() else None


def find_proton() -> str:
    """The newest Proton under the usual Steam folders, or "" (plain wine)."""
    home = Path.home()
    roots = [home / ".local/share/Steam/compatibilitytools.d",
             home / ".steam/root/compatibilitytools.d",
             home / ".var/app/com.valvesoftware.Steam/data/Steam/compatibilitytools.d",
             Path("/usr/share/steam/compatibilitytools.d"),
             home / ".local/share/Steam/steamapps/common",
             home / ".steam/root/steamapps/common"]
    found = []
    for root in roots:
        try:
            for d in root.iterdir():
                if "proton" in d.name.lower() and os.access(d / "proton", os.X_OK):
                    found.append(d / "proton")
        except OSError:
            continue
    if not found:
        return ""
    # GE builds first, then the highest version-looking name
    found.sort(key=lambda p: ("ge" in p.parent.name.lower(), p.parent.name))
    return str(found[-1])


def config_dir() -> Path:
    pd = portable_dir()
    if pd:
        return pd
    if WINDOWS:
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "wowlauncher"


@dataclass
class Server:
    name: str
    address: str                 # what goes in realmlist.wtf
    port: int = 3724             # the login server, for the status check
    realm_name: str = ""         # auto-select this realm; blank shows the list
    account: str = ""
    website: str = ""
    notes: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    @classmethod
    def from_dict(cls, d: dict) -> "Server":
        known = {k: d[k] for k in cls.__dataclass_fields__ if k in d}
        known["port"] = int(known.get("port") or 3724)
        return cls(**known)


@dataclass
class Client:
    game_dir: str = ""
    # Linux only: how to start a Windows game. Blank proton runs WoW.exe
    # through plain `wine` instead.
    proton: str = "/usr/share/steam/compatibilitytools.d/proton-ge-custom/proton"
    prefix: str = str(Path.home() / ".local/share/proton-prefixes/wow-classic")
    steam_dir: str = str(Path.home() / ".local/share/Steam")
    gamemode: bool = True
    args: str = ""               # extra arguments for WoW.exe, e.g. -opengl
    close_on_launch: bool = False


@dataclass
class Settings:
    client: Client = field(default_factory=Client)
    servers: list[Server] = field(default_factory=list)
    selected: str = ""           # server id
    clear_cache_next: bool = False

    # -- persistence -------------------------------------------------------

    @classmethod
    def from_dict(cls, raw: dict) -> "Settings":
        client = Client(**{k: v for k, v in raw.get("client", {}).items()
                           if k in Client.__dataclass_fields__})
        servers = [Server.from_dict(s) for s in raw.get("servers", [])
                   if isinstance(s, dict) and s.get("name")]
        s = cls(client=client, servers=servers,
                selected=str(raw.get("selected", "")),
                clear_cache_next=bool(raw.get("clear_cache_next", False)))
        if not s.servers:
            s.servers = cls.defaults().servers
        return s

    @classmethod
    def load(cls, path: Path | None = None, base: Path | None = None) -> "Settings":
        """base: the portable folder (default: found next to the launcher)."""
        if path is None:
            base = base or portable_dir()
            path = (base or config_dir()) / "settings.json"
        first = not path.is_file()
        src = base / "portable.json" if first and base else path
        if first and not base:
            return cls.defaults()
        try:
            raw = json.loads(src.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"wowlauncher: cannot read {src}: {exc}; using defaults",
                  file=sys.stderr)
            return cls.defaults()
        s = cls.from_dict(raw)
        if base:
            s._base = base
            g = s.client.game_dir
            if g and not Path(g).expanduser().is_absolute():
                s._rel_game = g
                s.client.game_dir = str((base / g).resolve())
            if first and s.client.proton and not os.access(
                    os.path.expanduser(s.client.proton), os.X_OK):
                s.client.proton = find_proton()
        return s

    def save(self, path: Path | None = None) -> None:
        base = getattr(self, "_base", None)
        path = path or (base or config_dir()) / "settings.json"
        data = asdict(self)
        if base:
            # keep the game folder relative, as portable.json gave it, while it
            # still points there; a folder picked inside the portable one is
            # stored relative too, anything else as it is
            game = Path(self.client.game_dir).expanduser().resolve()
            rel = getattr(self, "_rel_game", None)
            if rel and (base / rel).resolve() == game:
                data["client"]["game_dir"] = rel
            elif game.is_relative_to(base.resolve()):
                data["client"]["game_dir"] = str(game.relative_to(base.resolve()))
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)

    @classmethod
    def defaults(cls) -> "Settings":
        s = cls()
        if not os.access(s.client.proton, os.X_OK):
            s.client.proton = find_proton()
        s.servers = [Server(name="Localhost", address="127.0.0.1",
                            notes="The realm running on this PC.")]
        s.selected = s.servers[0].id
        return s

    # -- lookups -----------------------------------------------------------

    def server(self, sid: str) -> Server | None:
        return next((s for s in self.servers if s.id == sid), None)

    def current(self) -> Server | None:
        return self.server(self.selected) or (self.servers[0] if self.servers else None)
