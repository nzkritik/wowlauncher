"""The launcher's own settings: the client to start and the server list.

Stored as JSON in the user config directory. Passwords are never in this file;
they live in the system keyring (see credstore.py), keyed by server id.
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

WINDOWS = os.name == "nt"


def config_dir() -> Path:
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
    def load(cls, path: Path | None = None) -> "Settings":
        path = path or config_dir() / "settings.json"
        if not path.is_file():
            return cls.defaults()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"wowlauncher: cannot read {path}: {exc}; using defaults",
                  file=sys.stderr)
            return cls.defaults()
        client = Client(**{k: v for k, v in raw.get("client", {}).items()
                           if k in Client.__dataclass_fields__})
        servers = [Server.from_dict(s) for s in raw.get("servers", [])
                   if isinstance(s, dict) and s.get("name")]
        return cls(client=client, servers=servers,
                   selected=str(raw.get("selected", "")),
                   clear_cache_next=bool(raw.get("clear_cache_next", False)))

    def save(self, path: Path | None = None) -> None:
        path = path or config_dir() / "settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)

    @classmethod
    def defaults(cls) -> "Settings":
        s = cls()
        s.servers = [Server(name="Localhost", address="127.0.0.1",
                            notes="The realm running on this PC.")]
        s.selected = s.servers[0].id
        return s

    # -- lookups -----------------------------------------------------------

    def server(self, sid: str) -> Server | None:
        return next((s for s in self.servers if s.id == sid), None)

    def current(self) -> Server | None:
        return self.server(self.selected) or (self.servers[0] if self.servers else None)
