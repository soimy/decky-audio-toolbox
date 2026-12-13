import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py_modules"))
import hdmi_receiver as avr


def frame(data):
    return struct.pack(">4sIIB3x", b"ISCP", 16, len(data), 1) + data


class TestReceiver(unittest.TestCase):
    def test_fragmented_and_unsolicited_frames(self):
        sock = Mock()
        data = frame(b"!1PWR01\r") + frame(
            b"!1IFAeARC,PCM,48 kHz,2.0 ch,Surround,5.1.2 ch,\x1a\r\n"
        )
        sock.recv.side_effect = [data[:10], data[10:29], data[29:]]
        info = avr.parse_info(avr.Reader(sock).query("IFA"))
        self.assertEqual(info["channels"], "2.0 ch")
        self.assertEqual(info["speakers"], "5.1.2 ch")
        sock.sendall.assert_called_once_with(frame(b"!1IFAQSTN\r"))

    def test_invalid_frames_and_no_writes(self):
        sock = Mock()
        sock.recv.return_value = b"x" * 32
        reader = avr.Reader(sock)
        with self.assertRaises(ValueError):
            reader.query("ARC")
        sock.sendall.assert_not_called()
        with self.assertRaises(ValueError):
            reader.query("IFA")

    def test_off_and_missing_carrier(self):
        with patch.object(avr, "receiver_config", return_value={"enabled": False}):
            self.assertEqual(avr.receiver_status()["state"], "off")
        self.assertEqual(avr.parse_info("N/A")["state"], "no_signal")
        result = avr.parse_info("ANALOG,,,,Dolby Audio - Surr,5.1.2 ch,")
        self.assertEqual(result["state"], "no_signal")
        self.assertEqual(result["listening"], "Dolby Audio - Surr")

    def test_lan_only(self):
        for addr in ("127.0.0.1", "203.0.113.1", "0.0.0.0", "bad"):
            with self.assertRaises(ValueError):
                avr.lan_ip(addr)

    @patch("hdmi_receiver.time.sleep")
    def test_stale_format_then_no_signal_then_lock(self, sleep):
        reader = Mock()
        reader.query.side_effect = [
            "eARC,Multich PCM,48 kHz,7.1 ch B,Surr,5.1.2 ch,",
            "N/A",
            "eARC,PCM,48 kHz,2.0 ch,Surr,5.1.2 ch,",
        ]
        info = avr.read_audio(reader, "2.0")
        self.assertEqual(info["channels"], "2.0 ch")
        self.assertEqual(sleep.call_count, 2)

    @patch("hdmi_receiver.time.sleep")
    def test_mismatch_reports_actual_layout(self, sleep):
        reader = Mock()
        reader.query.return_value = "eARC,PCM,48 kHz,2.0 ch,Surr,5.1.2 ch,"
        info = avr.read_audio(reader, "7.1")
        self.assertEqual(info["channels"], "2.0 ch")
        self.assertEqual(sleep.call_count, 5)


class TestPairing(unittest.TestCase):
    ip = "192.168.1.10"
    nri = frame(b"!1NRI<model>TX-RZ50</model><macaddress>aa:bb:cc:11:22:33</macaddress>\r")
    ecn = frame(b"!1ECNTX-RZ50/60128/XX/AABBCC112233\x19\r\n").ljust(255, b"\x00")
    ifa = frame(b"!1IFAeARC,PCM,48 kHz,2.0 ch,Surround,5.1.2 ch,\x1a\r\n")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)

        def patched(target):
            patcher = patch("hdmi_receiver." + target)
            self.addCleanup(patcher.stop)
            return patcher.start()

        patched("settings_dir").return_value = Path(temp.name)
        self.tcp = patched("socket.create_connection").return_value.__enter__.return_value
        self.udp = patched("socket.socket").return_value.__enter__.return_value
        self.udp.recv.return_value = self.ecn

    def test_search_only_returns_unique_valid_local_receivers(self):
        other = self.ecn.replace(b"TX-RZ50", b"TX-RZ70").replace(b"112233", b"445566")
        self.udp.recvfrom.side_effect = [
            (self.ecn, ("192.168.1.30", 60128)),
            (self.ecn, ("192.168.1.30", 60128)),
            (self.ecn, ("192.168.1.40", 60129)),
            (self.ecn, ("203.0.113.1", 60128)),
            (self.ecn[:12], ("192.168.1.4", 60128)),
            (self.ecn.replace(b"!1ECN", b"!1IFA"), ("192.168.1.5", 60128)),
            (other, ("192.168.1.9", 60128)),
            TimeoutError(),
        ]
        with patch.object(avr, "save_config") as save:
            self.assertEqual(
                avr.discover_receivers(),
                [
                    {"ip": "192.168.1.9", "model": "TX-RZ70"},
                    {"ip": "192.168.1.30", "model": "TX-RZ50"},
                ],
            )
            save.assert_not_called()
        self.udp.sendto.assert_called_once_with(frame(b"!xECNQSTN\r"), ("255.255.255.255", 60128))
        self.tcp.sendall.assert_not_called()

    def test_search_handles_silence_and_has_an_absolute_deadline(self):
        self.udp.recvfrom.side_effect = TimeoutError()
        self.assertEqual(avr.discover_receivers(), [])
        self.udp.recvfrom.side_effect = None
        self.udp.recvfrom.return_value = (self.ecn, (self.ip, 60128))
        self.udp.reset_mock()
        with patch("hdmi_receiver.time.monotonic", side_effect=[0, 0.1, 2]):
            self.assertEqual(avr.discover_receivers(), [{"ip": self.ip, "model": "TX-RZ50"}])
        self.udp.recvfrom.assert_called_once()

    def test_timeout_pairs_read_only_and_rechecks_identity_on_refresh(self):
        self.tcp.recv.side_effect = [TimeoutError(), self.ifa, self.ifa]
        avr.pair(self.ip)
        self.assertEqual(avr.receiver_config()["receiver_mac"], "AABBCC112233")
        self.assertTrue(avr.pairing()["readOnly"])
        self.assertFalse(avr.pairing()["recoverable"])
        self.assertEqual(avr.recover(None, ""), "unsupported")
        info = avr.receiver_status()
        self.assertTrue(info["readOnly"])
        self.assertEqual(info["channels"], "2.0 ch")
        self.assertEqual(self.udp.connect.call_args_list, [call((self.ip, 60128))] * 2)
        self.assertEqual(self.udp.send.call_args_list, [call(frame(b"!xECNQSTN\r"))] * 2)
        self.assertEqual(
            self.tcp.sendall.call_args_list,
            [call(frame(b"!1NRIQSTN\r")), call(frame(b"!1IFAQSTN\r")), call(frame(b"!1IFAQSTN\r"))],
        )
        for wrong in (self.ecn.replace(b"RZ50", b"RZ70"), self.ecn.replace(b"2233", b"2234")):
            self.udp.recv.return_value = wrong
            self.assertEqual(avr.receiver_status()["state"], "mismatch")

        # A new explicit verification can upgrade a read-only binding.
        self.tcp.recv.side_effect = [self.nri]
        avr.pair(self.ip)
        self.assertFalse(avr.pairing()["readOnly"])
        self.assertTrue(avr.pairing()["recoverable"])

    def test_read_only_can_use_nri_after_udp_timeout_without_granting_arc(self):
        self.tcp.recv.side_effect = [TimeoutError(), self.ifa, self.nri, self.ifa]
        avr.pair(self.ip)
        saved = avr.receiver_config()
        self.udp.recv.side_effect = TimeoutError()
        info = avr.receiver_status()
        self.assertTrue(info["readOnly"])
        self.assertEqual(info["channels"], "2.0 ch")
        self.assertEqual(avr.receiver_config(), saved)
        self.assertFalse(avr.pairing()["recoverable"])
        self.tcp.recv.side_effect = [self.nri.replace(b"22:33", b"22:34")]
        self.assertEqual(avr.receiver_status()["state"], "mismatch")
        self.tcp.recv.side_effect = [TimeoutError()]
        self.assertEqual(avr.receiver_status()["reason"], "receiver_timeout")

    def test_nri_mismatch_or_invalid_reply_never_falls_back(self):
        self.tcp.recv.side_effect = [
            self.nri,
            self.nri.replace(b"RZ50", b"RZ70"),
            self.nri.replace(b"22:33", b"22:34"),
            frame(b"!1NRI<model>TX-RZ50</model>\r"),
            self.nri[:30],
            TimeoutError(),
        ]
        avr.pair(self.ip)
        for _ in range(3):
            self.assertEqual(avr.receiver_status()["state"], "mismatch")
        self.assertEqual(avr.receiver_status()["state"], "offline")
        self.udp.send.assert_not_called()

    def test_existing_binding_can_read_on_timeout_but_recovery_still_requires_nri(self):
        self.tcp.recv.side_effect = [self.nri, TimeoutError(), self.ifa, TimeoutError()]
        avr.pair(self.ip)
        self.assertTrue(avr.receiver_status()["readOnly"])
        with self.assertRaises(TimeoutError):
            avr.recover(None, "")
        self.udp.send.assert_called_once()
        self.tcp.sendall.assert_called_with(frame(b"!1NRIQSTN\r"))

    def test_bad_discovery_or_missing_tcp_status_preserves_previous_pairing(self):
        self.tcp.recv.side_effect = [self.nri]
        avr.pair(self.ip)
        saved = avr.receiver_config()
        for packet in (
            self.ecn[:10],
            self.ecn[:30],
            self.ecn.replace(b"60128", b"60129"),
            self.ecn.replace(b"112233", b"11223X"),
            self.ecn.replace(b"!1ECN", b"!1IFA"),
            self.ecn + b"extra",
        ):
            with self.subTest(packet=packet[:52]):
                self.udp.recv.return_value = packet
                self.tcp.recv.side_effect = [TimeoutError()]
                with self.assertRaises(avr.AudioError):
                    avr.pair("192.168.1.11")
                self.assertEqual(avr.receiver_config(), saved)
        self.udp.recv.return_value = self.ecn
        self.tcp.recv.side_effect = [TimeoutError(), TimeoutError()]
        with self.assertRaisesRegex(avr.AudioError, "pair_timeout"):
            avr.pair("192.168.1.11")
        self.assertEqual(avr.receiver_config(), saved)


class TestRecovery(unittest.TestCase):
    def setUp(self):
        from test_audio import Server

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.pulse = Server()
        self.token = avr.discover(self.pulse).token
        self.reader = Mock()
        self.reader.check.side_effect = {
            "PWR": "01",
            "AMT": "00",
            "SLI": "12",
            "SLA": "07",
            "ARC": "01",
        }.__getitem__
        self.reader.query.return_value = "N/A"
        cfg = {"receiver_model": "TX-RZ50", "receiver_mac": "A" * 12}
        for name, value in (
            ("receiver_config", cfg),
            ("settings_dir", Path(self.temp.name)),
            ("active_pcm", True),
        ):
            patcher = patch.object(avr, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        conn = patch.object(avr, "connection")
        conn.start().return_value.__enter__.return_value = (self.reader, "")
        self.addCleanup(conn.stop)
        delay = patch("hdmi_receiver.time.sleep")
        delay.start()
        self.addCleanup(delay.stop)

    def test_valid_and_wrong_input_skip_reset(self):
        self.reader.query.return_value = "eARC,PCM,48 kHz,2.0 ch,Surr,5.1.2 ch,"
        self.assertEqual(avr.recover(self.pulse, self.token), "healthy")
        self.reader.query.return_value = "N/A"
        self.reader.check.side_effect = None
        self.reader.check.return_value = "00"
        self.assertEqual(avr.recover(self.pulse, self.token), "skipped")
        self.reader.arc.assert_not_called()

    def test_repair_and_rate_limit(self):
        self.reader.query.side_effect = ["N/A"] * 4 + ["eARC,PCM,48 kHz,2.0 ch,Surr,5.1.2 ch,"]
        self.assertEqual(avr.recover(self.pulse, self.token), "repaired")
        self.assertEqual([c.args for c in self.reader.arc.call_args_list], [(False,), (True,)])
        self.reader.query.side_effect = None
        self.assertEqual(avr.recover(self.pulse, self.token), "limited")
        self.assertEqual(self.reader.arc.call_count, 2)

    def test_interrupted_reset_only_reenables(self):
        self.reader.arc.side_effect = [None, OSError(), OSError()]
        with self.assertRaises(OSError):
            avr.recover(self.pulse, self.token)
        self.reader.arc.side_effect = None
        self.assertEqual(avr.recover(self.pulse, self.token), "reenabled")
        self.assertEqual(
            [c.args for c in self.reader.arc.call_args_list], [(False,), (True,), (True,), (True,)]
        )

    def test_off_timeout_still_reenables(self):
        self.reader.arc.side_effect = [TimeoutError(), None]
        with self.assertRaises(TimeoutError):
            avr.recover(self.pulse, self.token)
        self.assertEqual([c.args for c in self.reader.arc.call_args_list], [(False,), (True,)])
