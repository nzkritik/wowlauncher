"""Tests for the parts that write into the game folder. Stdlib unittest only:

    python3 -m unittest discover -s tests
"""

import tempfile
import unittest
from pathlib import Path

from wowlauncher import client
from wowlauncher.settings import Server, Settings

CONFIG = ('SET gxWindow "1"\r\nSET realmList "127.0.0.1"\r\nSET MusicVolume "0.1"\r\n'
          'SET realmName "Classic"\r\nSET realmlist "duplicate"\r\n')


class ClientFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.game = Path(self.tmp.name)
        (self.game / "WTF").mkdir()
        (self.game / "WTF" / "Config.wtf").write_bytes(CONFIG.encode())
        (self.game / "realmlist.wtf").write_bytes(b"set realmlist 127.0.0.1\r\n")

    def tearDown(self):
        self.tmp.cleanup()

    def cfg(self) -> str:
        return (self.game / "WTF" / "Config.wtf").read_bytes().decode()

    def test_apply_keeps_other_lines_and_crlf(self):
        client.apply_server(self.game, Server(name="LAN", address="192.168.5.222",
                                              realm_name="Classic", account="DOM"))
        text = self.cfg()
        self.assertIn('SET gxWindow "1"\r\n', text)
        self.assertIn('SET MusicVolume "0.1"\r\n', text)
        self.assertIn('SET realmList "192.168.5.222"\r\n', text)
        self.assertIn('SET accountName "DOM"\r\n', text)
        self.assertEqual(text.lower().count("set realmlist"), 1, "duplicate dropped")
        self.assertEqual((self.game / "realmlist.wtf").read_bytes(),
                         b"set realmlist 192.168.5.222\r\n")

    def test_blank_realm_name_and_account_are_removed(self):
        client.apply_server(self.game, Server(name="Pub", address="logon.example.org"))
        text = self.cfg()
        self.assertNotIn("realmName", text)
        self.assertNotIn("accountName", text)

    def test_backup_made_once(self):
        client.apply_server(self.game, Server(name="A", address="10.0.0.1"))
        client.apply_server(self.game, Server(name="B", address="10.0.0.2"))
        bak = self.game / "WTF" / "Config.wtf.before-wowlauncher"
        self.assertEqual(bak.read_bytes().decode(), CONFIG)

    def test_port_goes_into_realmlist(self):
        s = Server(name="P", address="logon.example.org", port=3725)
        self.assertEqual(client.realmlist_value(s), "logon.example.org:3725")

    def test_missing_config_is_created(self):
        (self.game / "WTF" / "Config.wtf").unlink()
        client.apply_server(self.game, Server(name="A", address="10.0.0.1", account="X"))
        self.assertIn('SET realmList "10.0.0.1"', self.cfg())

    def test_bad_values_never_written(self):
        for bad in (Server(name="x", address="1.2.3.4 evil"),
                    Server(name="x", address="1.2.3.4", account='a"b'),
                    Server(name="x", address="1.2.3.4", realm_name="r\nSET x 1")):
            with self.assertRaises(client.LaunchError):
                client.apply_server(self.game, bad)
        self.assertEqual(self.cfg(), CONFIG)

    def test_symlinked_config_refused(self):
        real = self.game / "elsewhere.txt"
        real.write_text("keep")
        cfg = self.game / "WTF" / "Config.wtf"
        cfg.unlink()
        cfg.symlink_to(real)
        with self.assertRaises(client.LaunchError):
            client.apply_server(self.game, Server(name="A", address="10.0.0.1"))
        self.assertEqual(real.read_text(), "keep")

    def test_clear_cache(self):
        wdb = self.game / "WDB"
        wdb.mkdir()
        for n in ("itemcache.wdb", "questcache.wdb"):
            (wdb / n).write_bytes(b"x")
        self.assertEqual(client.clear_cache(self.game), 2)
        self.assertFalse(wdb.exists())
        self.assertEqual(client.clear_cache(self.game), 0)


class SettingsFile(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "settings.json"
            s = Settings.defaults()
            s.servers.append(Server(name="LAN", address="192.168.5.222", account="DOM"))
            s.client.game_dir = "/games/wow"
            s.save(path)
            t = Settings.load(path)
        self.assertEqual([x.name for x in t.servers], ["Localhost", "LAN"])
        self.assertEqual(t.client.game_dir, "/games/wow")
        self.assertNotIn("password", path.name)


if __name__ == "__main__":
    unittest.main()


class Portable(unittest.TestCase):
    def test_relative_game_dir_and_local_settings(self):
        import json
        with tempfile.TemporaryDirectory() as t:
            base = Path(t)
            (base / "Client" / "WoW").mkdir(parents=True)
            base = base / "Launcher"
            base.mkdir()
            (base / "portable.json").write_text(json.dumps({
                "client": {"game_dir": "../Client/WoW", "proton": "/nonexistent/proton"},
                "servers": [{"name": "This PC", "address": "127.0.0.1", "realm_name": "Classic"}],
            }))
            s = Settings.load(base=base)
            self.assertEqual(Path(s.client.game_dir), (Path(t) / "Client" / "WoW").resolve())
            self.assertNotEqual(s.client.proton, "/nonexistent/proton")
            self.assertEqual(s.current().name, "This PC")
            s.save()
            saved = json.loads((base / "settings.json").read_text())
            self.assertEqual(saved["client"]["game_dir"], "../Client/WoW")
            # the whole folder moves: the relative path follows it
            moved = Path(t + "-moved")
            Path(t).rename(moved)
            try:
                again = Settings.load(base=moved / "Launcher")
                self.assertEqual(Path(again.client.game_dir), (moved / "Client" / "WoW").resolve())
                # a game folder elsewhere stays absolute
                again.client.game_dir = "/elsewhere/WoW"
                again.save()
                saved = json.loads((moved / "Launcher" / "settings.json").read_text())
                self.assertEqual(saved["client"]["game_dir"], "/elsewhere/WoW")
            finally:
                moved.rename(t)


class PortableLog(unittest.TestCase):
    def test_log_beside_a_portable_launcher(self):
        from unittest import mock
        from wowlauncher import client
        with tempfile.TemporaryDirectory() as t:
            with mock.patch.object(client, "portable_dir", return_value=Path(t)):
                self.assertEqual(client.log_path(), Path(t) / "launch.log")
            with mock.patch.object(client, "portable_dir", return_value=None):
                self.assertNotEqual(client.log_path().parent, Path(t))
