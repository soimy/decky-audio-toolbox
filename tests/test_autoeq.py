import hashlib
import json
import ssl
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py_modules"))
from hdmi_audio import AudioError
from hdmi_catalog import Catalog, fetch, https_context, parse_index, validate
from hdmi_eq import Equalizer, outputs

INDEX = """# Index
- [Example One](./Lab/over-ear/Example%20One) by Lab
- [Logitech G PRO X LIGHTSPEED](./Rtings/HMS%20II.3%20over-ear/Logitech%20G%20PRO%20X%20LIGHTSPEED) by Rtings
- [Example Two](./Lab/in-ear/Example%20Two) by Lab
"""
CURVE = "Preamp: -4.5 dB\nFilter 1: ON PK Fc 2100 Hz Gain 3.5 dB Q 0.8\n"
SECOND = CURVE.replace("2100", "4450")


def node(name="alsa_output.usb-Example.analog-stereo", idx=7, api="alsa", channels=2):
    return {
        "id": idx,
        "type": "PipeWire:Interface:Node",
        "info": {
            "props": {
                "node.name": name,
                "object.serial": idx + 2,
                "media.class": "Audio/Sink",
                "device.api": api,
                "node.description": "Example One",
                "audio.channels": channels,
            },
            "params": {"PropInfo": [{"name": "audioconvert.filter-graph.N"}]},
        },
    }


class TestCatalog(unittest.TestCase):
    selected = "9"

    def equalizer(self, folder):
        return Equalizer(folder, lambda: self.selected)

    def test_decky_uses_host_ca_bundle_and_verifies_certificates(self):
        with patch("hdmi_catalog.ssl.create_default_context") as create:
            create.return_value.load_verify_locations.side_effect = [FileNotFoundError(), None]
            context = https_context()
            self.assertEqual(context.load_verify_locations.call_count, 2)
            context.load_verify_locations.assert_called_with(cafile="/etc/ssl/cert.pem")
        with patch("hdmi_catalog.http.client.HTTPSConnection") as connect:
            conn = connect.return_value
            conn.request.side_effect = ssl.SSLCertVerificationError()
            with self.assertRaisesRegex(AudioError, "certificate"):
                fetch("INDEX.md", 4096)
            ctx = connect.call_args.kwargs["context"]
            self.assertTrue(ctx.check_hostname)
            self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
            conn.close.assert_called_once()

    def test_refresh_and_caching(self):
        c = Catalog()
        with patch(
            "hdmi_catalog.fetch",
            side_effect=[(INDEX, "a"), (None, "a"), (INDEX.replace("Two", "Three"), "b")],
        ) as get:
            self.assertEqual(
                c.search("", 0, "PRO X", "USB046d:0aba")["items"][0]["source"], "Rtings"
            )
            self.assertEqual(c.search("example", 0, "", "")["total"], 2)
            self.assertEqual(get.call_count, 1)
            c.search("test", 0, "", "", True)
            self.assertEqual(get.call_args.args[-1], "a")
            self.assertEqual(c.search("three", 0, "", "", True)["total"], 1)

    def test_model_word_boundary_beats_shorter_substring(self):
        text = """- [Denon AH-D600](./Lab/over-ear/Denon%20AH-D600) by Lab
- [Sennheiser HD 600](./Lab/over-ear/Sennheiser%20HD%20600) by Lab
"""
        with patch("hdmi_catalog.fetch", return_value=(text, "")):
            c = Catalog()
            for query in ("HD 600", "HD600", "hd-600"):
                self.assertEqual(
                    c.search(query, 0, "", "")["items"][0]["name"], "Sennheiser HD 600"
                )
            self.assertEqual(c.search("AH-D600", 0, "", "")["items"][0]["name"], "Denon AH-D600")

    def test_bad_input(self):
        with self.assertRaises(AudioError):
            parse_index("- [Model](./../..//other) by Lab")
        for bad in [
            "",
            CURVE + "exec",
            CURVE.replace("3.5 dB", "88 dB"),
            CURVE.replace("-4.5", "6.2"),
        ]:
            with self.assertRaisesRegex(AudioError, "invalid_curve"):
                validate(bad)
        with self.assertRaises(AudioError):
            Catalog().download("https://example.com")

    def test_supported_outputs_only(self):
        desktop = [
            node(),
            node("bluez_output.AA.1", 2, "bluez5"),
            node("alsa_output.card.hdmi-stereo", 4),
            node("alsa_output.card.iec958-stereo", 6),
            node("fake", 9),
            node("alsa_output.card", 1, channels=6),
        ]
        self.assertEqual(len(outputs(desktop)), 2)
        self.assertEqual(outputs([node(), node()]), {})

    def test_virtual_filter_with_hardware_properties_is_excluded(self):
        for flags in ({"node.virtual": True}, {"device.class": "filter"}):
            output = node()
            output["info"]["props"].update(flags)
            self.assertEqual(outputs([output]), {})

    def test_apply_cache_restart_disable_replace_forget(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("hdmi_eq.devices", return_value=outputs([node()])) as devices,
            patch("hdmi_eq.pw_command") as pw,
            patch(
                "hdmi_catalog.fetch", side_effect=[(INDEX, "v1"), (CURVE, ""), (SECOND, "")]
            ) as fetch,
        ):
            base = Path(folder)
            e = self.equalizer(base)
            device = next(iter(devices.return_value))
            listing = e.search(device, "example", 0, True)
            self.assertFalse(list(base.iterdir()))
            p, q = [r["id"] for r in listing["items"]]
            with self.assertRaises(AudioError):
                e.set(device, "old", p, "load")
            e.set(device, "9", p, "load")
            self.assertIn("Example%20One%20ParametricEQ.txt", fetch.call_args.args[0])
            self.assertEqual(len(list(e.curves.glob("*.txt"))), 1)
            self.assertEqual(list(e.curves.glob("*.txt"))[0].read_text(), CURVE)
            self.assertEqual(pw.call_args.args[:4], ("pw-cli", "set-param", "7", "Props"))
            self.assertIn("param_eq", pw.call_args.args[-1])
            e.set(device, "9", "", "off")
            self.assertEqual(json.loads(pw.call_args.args[-1])["params"][1], "")
            self.assertFalse(e.status()["devices"][0]["enabled"])
            e.set(device, "9", "", "on")
            e = self.equalizer(base)
            self.assertTrue(e.refresh())
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(e.status()["devices"][0]["preset"]["name"], "Example One")
            e.catalog.entries = parse_index(INDEX)
            e.set(device, "9", q, "load")
            self.assertEqual([p.read_text() for p in e.curves.glob("*.txt")], [SECOND])
            e.set(device, "9", "", "forget")
            self.assertEqual(list(e.curves.glob("*.txt")), [])

    def test_failure_does_not_cache_or_apply_to_changed_device(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("hdmi_eq.devices", return_value=outputs([node()])) as devices,
            patch("hdmi_catalog.fetch", return_value=(CURVE, "")),
            patch("hdmi_eq.pw_command", side_effect=AudioError("eq_failed")),
        ):
            e = self.equalizer(Path(folder))
            e.catalog.entries = parse_index(INDEX)
            with self.assertRaisesRegex(AudioError, "eq_failed"):
                e.set(next(iter(devices.return_value)), "9", next(iter(e.catalog.entries)), "load")
            self.assertEqual(list(e.curves.glob("*.txt")), [])
            self.assertFalse(e.file.exists())

    def test_replug_and_device_isolation(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("hdmi_eq.devices", return_value=outputs([node()])) as devices,
            patch("hdmi_catalog.fetch", return_value=(CURVE, "")),
            patch("hdmi_eq.pw_command") as pw,
        ):
            e = self.equalizer(Path(folder))
            e.catalog.entries = parse_index(INDEX)
            e.set(next(iter(devices.return_value)), "9", next(iter(e.catalog.entries)), "load")
            devices.return_value = outputs(
                [node(idx=12), node("bluez_output.example.1", 17, "bluez5")]
            )
            self.selected = "14"
            self.assertTrue(e.refresh())
            self.assertEqual(pw.call_count, 2)
            self.assertEqual(pw.call_args.args[2], "12")
            (e.curves / (hashlib.sha256(CURVE.encode()).hexdigest() + ".txt")).write_text("invalid")
            self.assertFalse(self.equalizer(Path(folder)).refresh())
            self.assertEqual(pw.call_count, 2)

    def test_online_failure_keeps_previously_selected_profile(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("hdmi_eq.devices", return_value=outputs([node()])) as device_list,
            patch("hdmi_eq.pw_command") as pw,
            patch("hdmi_catalog.fetch", side_effect=[(CURVE, ""), AudioError("network")]),
        ):
            eq = self.equalizer(Path(folder))
            eq.catalog.entries = parse_index(INDEX)
            first, second, *_ = eq.catalog.entries
            device = next(iter(device_list.return_value))
            eq.set(device, "9", first, "load")
            with self.assertRaisesRegex(AudioError, "network"):
                eq.set(device, "9", second, "load")
            self.assertEqual(eq.status()["devices"][0]["preset"]["id"], first)
            self.assertEqual(pw.call_count, 1)
            self.assertEqual(len(list(eq.curves.iterdir())), 1)

    def test_same_curve_shared_until_last_device_forgets(self):
        two = outputs([node(), node("bluez_output.example.1", 17, "bluez5")])
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("hdmi_eq.devices", return_value=two),
            patch("hdmi_eq.pw_command"),
            patch("hdmi_catalog.fetch", return_value=(CURVE, "")),
        ):
            eq = self.equalizer(Path(folder))
            eq.catalog.entries = parse_index(INDEX)
            first, second = two
            for device in two.values():
                self.selected = device["serial"]
                eq.set(device["id"], device["serial"], next(iter(eq.catalog.entries)), "load")
            self.selected = two[first]["serial"]
            eq.set(first, two[first]["serial"], "", "forget")
            self.assertEqual(len(list(eq.curves.iterdir())), 1)
            self.selected = two[second]["serial"]
            eq.set(second, two[second]["serial"], "", "forget")
            self.assertFalse(list(eq.curves.iterdir()))

    def test_pause_on_speakers_reselect_and_keep_user_disabled(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("hdmi_eq.devices", return_value=outputs([node()])),
            patch("hdmi_catalog.fetch", return_value=(CURVE, "")),
            patch("hdmi_eq.pw_command") as pw,
        ):
            eq = self.equalizer(Path(folder))
            eq.catalog.entries = parse_index(INDEX)
            key = next(iter(outputs([node()])))
            eq.set(key, "9", next(iter(eq.catalog.entries)), "load")
            saved = eq.file.read_bytes()
            self.selected = ""
            self.assertTrue(eq.refresh())
            self.assertEqual(json.loads(pw.call_args.args[-1])["params"][1], "")
            self.assertEqual(eq.file.read_bytes(), saved)
            self.assertFalse(eq.status()["devices"][0]["enabled"])
            self.assertFalse(eq.refresh())
            self.assertFalse(self.equalizer(Path(folder)).refresh())
            with self.assertRaisesRegex(AudioError, "changed"):
                eq.set(key, "9", "", "on")
            self.assertEqual(pw.call_count, 2)
            self.selected = "9"
            self.assertTrue(eq.refresh())
            self.assertIn("param_eq", pw.call_args.args[-1])
            eq.set(key, "9", "", "off")
            self.selected = ""
            self.assertFalse(eq.refresh())
            self.selected = "9"
            self.assertFalse(eq.refresh())
            self.assertFalse(self.equalizer(Path(folder)).refresh())
            self.assertEqual(pw.call_count, 4)

    def test_download_finishing_after_default_changed_does_not_install_filter(self):
        def change_output(*args):
            self.selected = ""
            return CURVE, ""

        with (
            tempfile.TemporaryDirectory() as folder,
            patch("hdmi_eq.devices", return_value=outputs([node()])) as sinks,
            patch("hdmi_catalog.fetch", side_effect=change_output),
            patch("hdmi_eq.pw_command") as pw,
        ):
            eq = self.equalizer(Path(folder))
            eq.catalog.entries = parse_index(INDEX)
            with self.assertRaisesRegex(AudioError, "changed"):
                eq.set(next(iter(sinks.return_value)), "9", next(iter(eq.catalog.entries)), "load")
            pw.assert_not_called()
            self.assertFalse(eq.saved)
            self.assertFalse(list(eq.curves.glob("*.txt")))

    def test_only_selected_headset_gets_its_own_curve(self):
        two = outputs([node(), node("bluez_output.example.1", 17, "bluez5")])
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("hdmi_eq.devices", return_value=two),
            patch("hdmi_catalog.fetch", side_effect=[(CURVE, ""), (SECOND, "")]),
            patch("hdmi_eq.pw_command") as pw,
        ):
            eq = self.equalizer(Path(folder))
            eq.catalog.entries = parse_index(INDEX)
            for d, profile in zip(two.values(), eq.catalog.entries):
                self.selected = d["serial"]
                eq.refresh()
                eq.set(d["id"], d["serial"], profile, "load")
            self.assertEqual([call.args[2] for call in pw.call_args_list], ["7", "7", "17"])
            pw.reset_mock()
            self.selected = "9"
            self.assertTrue(eq.refresh())
            self.assertEqual([call.args[2] for call in pw.call_args_list], ["17", "7"])
            self.assertEqual(json.loads(pw.call_args_list[0].args[-1])["params"][1], "")
            self.assertIn(hashlib.sha256(CURVE.encode()).hexdigest(), pw.call_args.args[-1])
            self.assertEqual(eq.applied, {next(iter(two)): "9"})
            self.assertFalse(eq.refresh())
            self.assertTrue(eq.refresh(unload=True))
            self.assertEqual(eq.applied, {})
