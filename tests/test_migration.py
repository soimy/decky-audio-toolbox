import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py_modules"))
from hdmi_store import migrate_settings, read_config, save_config
from main import Plugin


class TestRename(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.old = Path(tmp.name) / "decky-hdmi-audio"
        self.new = Path(tmp.name) / "decky-audio-toolbox"
        self.new.mkdir()
        self.digest = "c" * 64
        self.curve = Path("curves") / (self.digest + ".txt")
        (self.old / "curves").mkdir(parents=True)
        (self.old / self.curve).write_bytes(b"curve")
        save_config(self.old / "preferences.json", {"enabled": True, "modes": {"steam:12": "5.1"}})
        save_config(
            self.old / "receiver.json",
            {
                "receiver_ip": "192.168.1.2",
                "receiver_model": "TX-RZ50",
                "receiver_mac": "A" * 12,
            },
        )
        save_config(self.old / "arc.json", {"pending": "A" * 12})
        save_config(
            self.old / "equalizers.json",
            {
                "device": {"enabled": True, "digest": self.digest, "preset": {"name": "Headset"}},
            },
        )

    def test_import_precedes_app_and_eq_load_and_preserves_guard(self):
        with patch.dict(os.environ, {"DECKY_PLUGIN_SETTINGS_DIR": str(self.new)}):
            plugin = Plugin()
            self.assertEqual(plugin._apps.values, {"steam:12": "5.1"})
            self.assertEqual(plugin._eq.saved["device"]["digest"], self.digest)
            self.assertEqual(plugin._lock.name, "decky-audio-toolbox.lock")
        for name in (
            "preferences.json",
            "receiver.json",
            "arc.json",
            "equalizers.json",
            self.curve,
        ):
            self.assertEqual((self.old / name).read_bytes(), (self.new / name).read_bytes())
        save_config(self.new / "receiver.json", {})
        migrate_settings(self.new)
        self.assertEqual(read_config(self.new / "receiver.json"), {})

    def test_only_plugin_settings_and_curve_files_are_imported(self):
        (self.old / "unrelated.txt").write_text("unused")
        (self.old / "curves/notes.txt").write_text("unused")
        extra = Path("curves") / ("d" * 64 + ".txt")
        (self.old / extra).symlink_to(self.old / "unrelated.txt")
        migrate_settings(self.new)
        self.assertFalse((self.new / "unrelated.txt").exists())
        self.assertEqual(list((self.new / "curves").iterdir()), [self.new / self.curve])

    def test_existing_folder_is_untouched(self):
        save_config(self.new / "preferences.json", {"enabled": False})
        migrate_settings(self.new)
        self.assertEqual(read_config(self.new / "preferences.json"), {"enabled": False})
        self.assertFalse((self.new / "receiver.json").exists())
