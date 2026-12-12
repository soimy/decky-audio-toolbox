import struct
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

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

    def test_lan_only_and_identity(self):
        for addr in ("127.0.0.1", "203.0.113.1", "0.0.0.0", "bad"):
            with self.assertRaises(ValueError):
                avr.lan_ip(addr)
        self.assertTrue(avr.matches({"receiver_model": "Example"}, "<model>Example</model>"))
        self.assertFalse(avr.matches({"receiver_model": "Example"}, "<model>Other</model>"))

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
