"""Everything that touches the game client: its config files, its cache, and
starting it. No Qt here, so it can be tested on its own.

The 1.12 client takes the login server from realmlist.wtf, and remembers
realmList / realmName / accountName in WTF/Config.wtf. The launcher writes
those and leaves every other line of Config.wtf exactly as it was.
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
from pathlib import Path

from .settings import WINDOWS, Client, Server, portable_dir

HOST_RX = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?\Z")  # \Z, not $: no trailing newline
# Written between double quotes in Config.wtf, so no quotes, backslashes or
# line breaks; 1.12 account and realm names never need them.
TEXT_RX = re.compile(r'^[^"\\\r\n]{0,64}\Z')
CVAR_RX = re.compile(r'^\s*SET\s+(\S+)\s+"(.*)"\s*$', re.IGNORECASE)


class LaunchError(RuntimeError):
    pass


def validate(server: Server) -> list[str]:
    """Problems that would end up written into the client's files."""
    errs = []
    if not server.name.strip():
        errs.append("a name is needed")
    if not HOST_RX.match(server.address):
        errs.append("the address must be a host name or IP, without spaces or a port")
    if not 1 <= int(server.port) <= 65535:
        errs.append("the port must be 1-65535")
    for label, value in (("realm name", server.realm_name), ("account", server.account)):
        if not TEXT_RX.match(value):
            errs.append(f"the {label} cannot contain quotes, backslashes or line breaks")
    return errs


def realmlist_value(server: Server) -> str:
    return server.address if server.port == 3724 else f"{server.address}:{server.port}"


# --- config files ----------------------------------------------------------------

def _read_lines(path: Path) -> tuple[list[str], str]:
    raw = path.read_bytes().decode("utf-8", errors="replace") if path.is_file() else ""
    newline = "\r\n" if "\r\n" in raw else "\n"
    return raw.splitlines(), newline


def _write_atomic(path: Path, text: str) -> None:
    if path.is_symlink():
        raise LaunchError(f"refusing to write through a symlink: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.wowlauncher-tmp")
    tmp.write_bytes(text.encode("utf-8"))
    os.replace(tmp, path)


def backup_once(path: Path) -> None:
    """Keep the file as it was before the launcher first touched it."""
    bak = path.with_name(path.name + ".before-wowlauncher")
    if path.is_file() and not bak.exists():
        shutil.copy2(path, bak)


def set_cvars(path: Path, values: dict[str, str | None]) -> None:
    """Set (or, for None, remove) SET lines in Config.wtf, keeping the rest.

    Matching is case-insensitive, like the client's own; the first matching
    line is rewritten in place and any duplicates are dropped.
    """
    lines, nl = _read_lines(path)
    wanted = {k.lower(): (k, v) for k, v in values.items()}
    done: set[str] = set()
    out = []
    for line in lines:
        m = CVAR_RX.match(line)
        key = m.group(1).lower() if m else None
        if key in wanted:
            if key in done:
                continue
            done.add(key)
            name, value = wanted[key]
            if value is not None:
                out.append(f'SET {m.group(1)} "{value}"')
            continue
        out.append(line)
    for key, (name, value) in wanted.items():
        if key not in done and value is not None:
            out.append(f'SET {name} "{value}"')
    _write_atomic(path, nl.join(out) + nl)


def read_cvar(path: Path, name: str) -> str | None:
    lines, _ = _read_lines(path)
    for line in lines:
        m = CVAR_RX.match(line)
        if m and m.group(1).lower() == name.lower():
            return m.group(2)
    return None


def apply_server(game_dir: Path, server: Server) -> None:
    """Point the client at a server: realmlist.wtf and Config.wtf."""
    errs = validate(server)
    if errs:
        raise LaunchError("; ".join(errs))
    value = realmlist_value(server)
    rl = game_dir / "realmlist.wtf"
    _, nl = _read_lines(rl)
    backup_once(rl)
    _write_atomic(rl, f"set realmlist {value}{nl}")
    cfg = game_dir / "WTF" / "Config.wtf"
    backup_once(cfg)
    set_cvars(cfg, {
        "realmList": value,
        # A realmName from another server would auto-select a realm that does
        # not exist there, so it is always set or removed, never left over.
        "realmName": server.realm_name or None,
        "accountName": server.account or None,
    })


def clear_cache(game_dir: Path) -> int:
    """Delete the client's WDB cache. Returns the number of files removed."""
    wdb = game_dir / "WDB"
    if wdb.is_symlink() or not wdb.is_dir():
        return 0
    count = sum(1 for p in wdb.rglob("*") if p.is_file())
    shutil.rmtree(wdb)
    return count


# --- the game --------------------------------------------------------------------

def check_client(client: Client) -> list[str]:
    errs = []
    game = Path(client.game_dir).expanduser()
    if not client.game_dir or not (game / "WoW.exe").is_file():
        errs.append(f"WoW.exe not found in {client.game_dir or '(game folder not set)'}")
    if not WINDOWS:
        if client.proton and not os.access(os.path.expanduser(client.proton), os.X_OK):
            errs.append(f"Proton not found: {client.proton}")
        if not client.proton and not shutil.which("wine"):
            errs.append("no Proton set and wine is not installed")
    return errs


def log_path() -> Path:
    # A portable copy (a repack) keeps its log beside it, apart from any
    # installed launcher on the same PC.
    pd = portable_dir()
    if pd:
        return pd / "launch.log"
    if WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    else:
        base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "wowlauncher" / "launch.log"


def launch_command(client: Client) -> tuple[list[str], dict[str, str]]:
    game = Path(client.game_dir).expanduser()
    exe = str(game / "WoW.exe")
    extra = client.args.split() if client.args.strip() else []
    if WINDOWS:
        return [exe, *extra], {}
    env = {}
    if client.proton:
        prefix = os.path.expanduser(client.prefix)
        env = {"STEAM_COMPAT_DATA_PATH": prefix,
               "STEAM_COMPAT_CLIENT_INSTALL_PATH": os.path.expanduser(client.steam_dir)}
        argv = [os.path.expanduser(client.proton), "run", exe, *extra]
    else:
        argv = ["wine", exe, *extra]
    if client.gamemode and shutil.which("gamemoderun"):
        argv = ["gamemoderun", *argv]
    return argv, env


def launch(client: Client) -> subprocess.Popen:
    errs = check_client(client)
    if errs:
        raise LaunchError("; ".join(errs))
    argv, extra_env = launch_command(client)
    if "STEAM_COMPAT_DATA_PATH" in extra_env:
        Path(extra_env["STEAM_COMPAT_DATA_PATH"]).mkdir(parents=True, exist_ok=True)
    log = log_path()
    log.parent.mkdir(parents=True, exist_ok=True)
    kwargs: dict = ({"creationflags": subprocess.DETACHED_PROCESS
                     | subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS
                    else {"start_new_session": True})
    with open(log, "wb") as out:
        return subprocess.Popen(argv, cwd=Path(client.game_dir).expanduser(),
                                env={**os.environ, **extra_env},
                                stdin=subprocess.DEVNULL, stdout=out,
                                stderr=subprocess.STDOUT, **kwargs)


def server_up(server: Server, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection((server.address, int(server.port)), timeout=timeout):
            return True
    except OSError:
        return False
