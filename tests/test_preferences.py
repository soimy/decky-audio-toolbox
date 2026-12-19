import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_audio import Server
from hdmi_audio import discover
from hdmi_preferences import AppModes, VACUUM_KEY, identify
from main import Plugin


class TestAppModes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.apps = AppModes(self.folder)
        self.p = Server()

    def choose(self, mode):
        from hdmi_audio import Switcher

        before = discover(self.p)
        after = Switcher(self.p).change(before.token, mode)
        self.apps.selected(before, after, mode)

    def test_remember_relaunch_and_exit(self):
        self.apps.enter(self.p, VACUUM_KEY, "VacuumTube")
        self.choose("2.0")
        self.apps.enter(self.p, "", "")
        self.assertEqual(discover(self.p).mode, "7.1")
        self.apps = AppModes(self.folder)
        self.apps.enter(self.p, VACUUM_KEY, "VacuumTube")
        self.assertEqual(discover(self.p).mode, "2.0")
        count = len(self.p.changes)
        self.apps.enter(self.p, VACUUM_KEY, "Other title")
        self.assertEqual(len(self.p.changes), count)
        self.apps.enter(self.p, "steam:222", "Other game")
        self.assertEqual(discover(self.p).mode, "7.1")
        self.assertNotIn("Other title", self.apps.path.read_text())

    def test_no_hijack_and_hotplug(self):
        self.apps.enter(self.p, "steam:45", "Game")
        self.choose("2.0")
        self.p.default = "usb"
        n = len(self.p.changes)
        self.apps.enter(self.p, "", "")
        self.apps.enter(self.p, "steam:45", "Game")
        self.assertEqual(len(self.p.changes), n)
        self.assertEqual(self.p.default, "usb")

    def test_multiple_apps_and_forget(self):
        self.apps.enter(self.p, "steam:45", "Game")
        self.choose("5.1")
        self.apps.enter(self.p, "steam:101", "Game")
        self.choose("2.0")
        self.apps.enter(self.p, "steam:45", "Game")
        self.assertEqual(discover(self.p).mode, "5.1")
        self.apps.edit("steam:45", "forget")
        self.apps.enter(self.p, "", "")
        self.assertEqual(discover(self.p).mode, "7.1")
        self.assertEqual(AppModes(self.folder).values, {"steam:101": "2.0"})
        self.apps.edit("", "pause")
        AppModes(self.folder).enter(self.p, "steam:101", "Game")
        self.assertEqual(discover(self.p).mode, "7.1")

    def test_shortcut_aliases_only_when_flatpak_is_alive(self):
        p = self.folder / ".flatpak/12345"
        p.mkdir(parents=True)
        (p / "info").write_text("[Application]\nname=rocks.shy.VacuumTube\n")
        (p / "pid").write_text(str(os.getpid()))
        for app in ("22", "93", ""):
            self.assertEqual(identify(app, "Youtube", self.folder)[0], VACUUM_KEY)
        self.assertEqual(identify("52", "Other", self.folder)[0], "steam:52")
        (p / "pid").unlink()
        self.assertEqual(identify("22", "Youtube", self.folder)[0], "steam:22")
        self.assertEqual(identify(str(999 << 32), "Game", self.folder)[0], "steam:999")


class TestController(unittest.IsolatedAsyncioTestCase):
    async def test_switch_and_app_poll_leave_external_playback_routes_alone(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(os.environ, {"DECKY_PLUGIN_SETTINGS_DIR": d}),
            patch("hdmi_eq.devices", return_value={}),
        ):
            app = Plugin()
            app._pulse = p = Server()
            app._runtime = Path(d)
            app._lock = Path(d) / "lock"
            virtual = dict(p.sink, name="input.vss-filter", index=99, properties={})
            usb = dict(
                p.sink,
                name="headset",
                index=51,
                active_port="analog-output-headphones",
                properties={"object.serial": "51"},
            )
            p.default = virtual["name"]
            p.streams[0]["sink"] = virtual["index"]
            items = p.items

            def devices_only(kind):
                self.assertIn(kind, ("cards", "sinks"))
                return items(kind) + ([usb, virtual] if kind == "sinks" else [])

            p.items = devices_only
            app._apps.values["steam:55"] = "2.0"
            await app.sync_app("55", "Game")
            self.assertEqual(app._selected_headphones(), "")
            self.assertFalse(p.changes)
            state = await app.get_status()
            target = next(d for d in state["devices"] if d["kind"] == "headphones")
            state = await app.set_output(target["token"])
            self.assertNotIn("error", state)
            self.assertEqual(app._selected_headphones(), "51")
            await app.sync_app("55", "Game")
            await app.sync_app("", "")
            await app.sync_app("", "")
            self.assertEqual(p.changes, [("set-default-sink", usb["name"])])
            self.assertEqual(p.streams[0]["sink"], virtual["index"])

    async def test_persistence_without_open_panel(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(os.environ, {"DECKY_PLUGIN_SETTINGS_DIR": d}),
            patch("hdmi_eq.devices", return_value={}),
        ):
            app = Plugin()
            app._pulse = Server()
            app._lock = Path(d) / "lock"
            app._runtime = Path(d)
            await app.sync_app("55", "Game")
            token = (await app.get_status())["output"]["token"]
            self.assertEqual((await app.set_mode(token, "2.0", "steam:45"))["error"], "changed")
            result = await app.set_mode(token, "2.0", "steam:55")
            self.assertEqual(result["app"]["saved"], "2.0")
            self.assertFalse(await app.sync_app("", ""))
            self.assertTrue(await app.sync_app("", ""))
            self.assertEqual((await app.get_status())["output"]["mode"], "7.1")
            self.assertTrue(await app.sync_app("55", "Game"))
            self.assertEqual((await app.get_status())["output"]["mode"], "2.0")

    async def test_explicit_output_switch_releases_previous_app_restoration(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(os.environ, {"DECKY_PLUGIN_SETTINGS_DIR": d}),
            patch("hdmi_eq.devices", return_value={}),
        ):
            app = Plugin()
            app._pulse = p = Server()
            app._lock = Path(d) / "lock"
            app._runtime = Path(d)
            usb = dict(
                p.sink,
                index=32,
                name="headset",
                active_port="analog-output-headphones",
                properties={},
            )
            items = p.items
            p.items = lambda kind: items(kind) + ([usb] if kind == "sinks" else [])
            await app.sync_app("55", "Game")
            state = await app.get_status()
            state = await app.set_mode(state["output"]["token"], "2.0", "steam:55")
            target = state["devices"][1]["token"]
            app._result = "running"
            self.assertEqual((await app.set_output(target))["error"], "busy")
            app._result = "idle"
            self.assertEqual((await app.set_output("invalid"))["error"], "changed")
            self.assertTrue(app._apps.owner)
            state = await app.set_output(target)
            self.assertNotIn("output", state)
            self.assertNotIn("error", state)
            self.assertTrue(state["devices"][1]["selected"])
            self.assertIsNone(app._apps.owner)
            state = await app.set_output(state["devices"][0]["token"])
            self.assertEqual(state["output"]["mode"], "2.0")
            await app.sync_app("", "")
            await app.sync_app("", "")
            self.assertEqual((await app.get_status())["output"]["mode"], "2.0")
