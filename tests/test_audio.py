import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py_modules"))

from hdmi_audio import AudioError, PROFILES, Switcher, discover, exclusive, levels

PORT = "hdmi-output-2"
CARD = "alsa_card.test"
CH = {
    "2.0": ["FL", "FR"],
    "5.1": ["FL", "FR", "RL", "RR", "FC", "LFE"],
    "7.1": ["FL", "FR", "RL", "RR", "FC", "LFE", "SL", "SR"],
}


class Server:
    """A new sink gets a new index and the default temporarily goes to USB."""

    def __init__(self, suffix="-extra2"):
        self.profiles = {m: "output:hdmi-" + p + suffix for m, p in PROFILES.items()}
        self.card = {
            "name": CARD,
            "profiles": {p: {"available": True} for p in self.profiles.values()},
            "ports": {
                PORT: {
                    "availability": "available",
                    "profiles": list(self.profiles.values()),
                    "properties": {"device.product.name": "Test TV"},
                }
            },
        }
        self.index = 100
        self.open("7.1")
        self.default = self.sink["name"]
        self.sink["mute"] = True
        self.sink["volume"] = {n: {"value": 38000} for n in CH["7.1"]}
        self.streams = [
            {"index": 1, "sink": self.index, "properties": {"object.serial": "12"}},
            {"index": 2, "sink": 9, "properties": {"object.serial": "13"}},
        ]
        self.changes = []
        self.hide = None
        self.fail = ""
        self.reuse = False

    def open(self, mode):
        self.index += 1
        self.card["active_profile"] = self.profiles[mode]
        self.sink = {
            "name": f"output.{self.index}",
            "index": self.index,
            "active_port": PORT,
            "channel_map": ",".join(CH[mode]),
            "mute": False,
            "sample_specification": "s16le",
            "volume": {n: {"value": 42000} for n in CH[mode]},
            "properties": {"device.name": CARD, "device.profile.name": self.profiles[mode][7:]},
        }

    def prime(self, sink):
        assert sink["name"] == self.default

    def items(self, kind):
        if kind == "cards":
            return [copy.deepcopy(self.card)]
        if kind == "sinks":
            return [] if self.card["active_profile"] == self.hide else [copy.deepcopy(self.sink)]
        if kind == "sink-inputs":
            return copy.deepcopy(self.streams)
        raise AssertionError(kind)

    def run(self, action, *args):
        if action == "get-default-sink":
            return self.default
        self.changes.append((action, *args))
        if self.fail == action:
            self.fail = ""
            raise AudioError("pulse")
        if action == "set-card-profile":
            assert args[0] == CARD
            self.open(next(m for m, p in self.profiles.items() if p == args[1]))
            self.default = "usb"
            self.streams[0]["sink"] = 9
            if self.reuse:
                self.streams[0]["properties"]["object.serial"] = "new"
        elif action == "set-default-sink":
            self.default = args[0]
        elif action == "set-sink-volume":
            self.sink["volume"] = {
                n: {"value": int(v)} for n, v in zip(self.sink["channel_map"].split(","), args[1:])
            }
        elif action == "set-sink-mute":
            self.sink["mute"] = args[1] == "1"
        elif action == "move-sink-input":
            assert args == ("1", self.sink["name"])
            self.streams[0]["sink"] = self.index
        else:
            raise AssertionError(action)


class TestSwitch(unittest.TestCase):
    def setUp(self):
        self.p = Server()

    def switch(self, mode):
        return Switcher(self.p, timeout=0).change(discover(self.p).token, mode)

    def test_cycle_with_port_suffix_mute_and_usb_fallback(self):
        for mode in ("2.0", "5.1", "7.1"):
            out = self.switch(mode)
            self.assertEqual(out.mode, mode)
            self.assertTrue(out.selected and out.sink["mute"])
            self.assertEqual(set(levels(out.sink).values()), {38000})
            self.assertEqual([s["sink"] for s in self.p.streams], [self.p.index, 9])

    def test_unsuffixed_and_channel_balance(self):
        self.p = Server("")
        self.p.sink["volume"]["FR"]["value"] = 20000
        self.assertEqual(levels(self.switch("2.0").sink), {"FL": 38000, "FR": 20000})

    def test_noop_and_unsupported(self):
        self.switch("7.1")
        self.p.card["profiles"][self.p.profiles["5.1"]]["available"] = False
        self.assertEqual(discover(self.p).status()["modes"], ["2.0", "7.1"])
        for m in ("5.1", "off", "pro-audio", "2.0; reboot"):
            with self.assertRaisesRegex(AudioError, "unsupported"):
                self.switch(m)
        self.assertFalse(self.p.changes)

    def test_reused_input_index_is_not_moved(self):
        self.p.reuse = True
        self.switch("2.0")
        self.assertEqual(self.p.streams[0]["sink"], 9)

    def test_lost_sink_rolls_back(self):
        self.p.hide = self.p.profiles["2.0"]
        with self.assertRaisesRegex(AudioError, "rolled_back"):
            self.switch("2.0")
        out = discover(self.p)
        self.assertTrue(out.selected and out.sink["mute"])
        self.assertEqual(out.mode, "7.1")

    def test_failed_set_volume_rolls_back(self):
        self.p.fail = "set-sink-volume"
        with self.assertRaisesRegex(AudioError, "rolled_back"):
            self.switch("2.0")
        self.assertEqual(discover(self.p).mode, "7.1")

    def test_reopen_returns_to_original(self):
        with patch("hdmi_audio.time.sleep"):
            out = self.switch("restore")
        self.assertTrue(out.selected)
        self.assertEqual(out.mode, "7.1")
        self.assertEqual(sum(c[0] == "set-card-profile" for c in self.p.changes), 2)

    def test_stale_click_or_headset(self):
        token = discover(self.p).token
        self.p.default = "usb"
        with self.assertRaisesRegex(AudioError, "changed"):
            Switcher(self.p).change(token, "2.0")
        with self.assertRaisesRegex(AudioError, "not_default"):
            self.switch("2.0")
        self.assertFalse(self.p.changes)
        self.assertTrue(self.switch("restore").selected)
        self.assertEqual(len(self.p.changes), 1)

    def test_unplugged_or_ambiguous(self):
        self.p.card["ports"][PORT]["availability"] = "unavailable"
        with self.assertRaisesRegex(AudioError, "no_hdmi"):
            discover(self.p)
        self.p.card["ports"][PORT]["availability"] = "available"
        self.p.default = "usb"
        items = self.p.items
        self.p.items = lambda kind: items(kind) * 2
        with self.assertRaisesRegex(AudioError, "ambiguous"):
            discover(self.p)

    def test_unexpected_new_volume_shape_reverts_profile(self):
        open_sink = self.p.open

        def incomplete(mode):
            open_sink(mode)
            if mode == "2.0":
                self.p.sink["volume"] = {}

        self.p.open = incomplete
        with self.assertRaisesRegex(AudioError, "rolled_back"):
            self.switch("2.0")
        self.assertEqual(discover(self.p).mode, "7.1")

    def test_disconnected_during_rollback(self):
        self.p.hide = self.p.profiles["2.0"]
        open_sink = self.p.open

        def unplugged(mode):
            open_sink(mode)
            self.p.card["ports"][PORT]["availability"] = "unavailable"

        self.p.open = unplugged
        with self.assertRaisesRegex(AudioError, "rollback_failed"):
            self.switch("2.0")
        self.assertEqual([c[0] for c in self.p.changes], ["set-card-profile"])

    def test_lock_and_existing_resume_helper(self):
        with tempfile.TemporaryDirectory() as root:
            lock = Path(root) / "test"
            with exclusive(lock):
                for args in [(lock,), (Path(root) / "other", lock)]:
                    with self.assertRaisesRegex(AudioError, "busy"), exclusive(*args):
                        self.fail("entered while locked")
            with exclusive(lock):
                pass


class TestHandshake(unittest.TestCase):
    @patch("hdmi_audio.subprocess.run")
    def test_only_prime_suspended_hdmi_with_silence(self, run):
        from hdmi_audio import Pulse

        sink = Server().sink
        for state in ("RUNNING", "IDLE"):
            Pulse().prime({**sink, "state": state})
        run.assert_not_called()
        Pulse().prime({**sink, "state": "SUSPENDED"})
        self.assertEqual(run.call_args.kwargs["input"], bytes(12000 * 2 * 8))
        self.assertIn("--device=" + sink["name"], run.call_args.args[0])

    @patch("hdmi_audio.subprocess.run", side_effect=FileNotFoundError)
    def test_pacat_optional(self, run):
        from hdmi_audio import Pulse

        Pulse().prime({**Server().sink, "state": "SUSPENDED"})
        run.assert_called_once()
