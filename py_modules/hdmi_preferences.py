"""Local, per-application PCM profiles with scoped exit restoration."""

import json
import re
from pathlib import Path

from hdmi_store import save_config
from hdmi_audio import PROFILES, AudioError, Switcher, discover

VACUUM = "rocks.shy.VacuumTube"
VACUUM_KEY = "flatpak:" + VACUUM


def vacuum_running(runtime):
    # Flatpak app directories persist across runs. Only live instances count.
    for info in (runtime / ".flatpak").glob("[0-9]*/info"):
        try:
            with info.open(encoding="utf-8") as file:
                if (
                    file.readline().strip() != "[Application]"
                    or file.readline().strip() != "name=" + VACUUM
                ):
                    continue
            pid = int((info.parent / "pid").read_text().strip())
            if pid > 1 and Path(f"/proc/{pid}").is_dir():
                return True
        except (OSError, ValueError):
            continue
    return False


def identify(appid, name, runtime):
    if not isinstance(name, str) or not isinstance(appid, str):
        raise AudioError("changed")
    name = name.strip()[:120]
    if not re.fullmatch(r"-?\d{1,20}", appid or "0"):
        raise AudioError("changed")
    # Steam exposes shortcut IDs in signed, unsigned and 64-bit game ID form.
    number = int(appid or "0")
    if number > 0xFFFFFFFF:
        number >>= 32
    if number < 0:
        number += 1 << 32
    if not 0 < number < 0xFFFFFFFF:
        number = 0
    if (not number or re.search(r"youtube|vacuum\s*tube", name, re.I)) and vacuum_running(runtime):
        return VACUUM_KEY, "VacuumTube"
    if not number:
        return "", ""
    return f"steam:{number}", name or f"Steam {number}"


class AppModes:
    def __init__(self, folder):
        self.path = folder / "preferences.json"
        self.enabled = True
        self.values = {}
        self.key = self.name = ""
        self.owner = self.baseline = None
        self.warning = None
        self._load()

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data.get("enabled"), bool) or not isinstance(data.get("modes"), dict):
                raise ValueError
            self.enabled = data["enabled"]
            self.values = {
                k: v
                for k, v in data["modes"].items()
                if (k == VACUUM_KEY or re.fullmatch(r"steam:\d{1,10}", k))
                and isinstance(v, str)
                and v in PROFILES
            }
        except FileNotFoundError:
            pass
        except (AttributeError, ValueError, OSError):
            self.enabled = False
            self.warning = "preferences"

    def _save(self, enabled, values):
        try:
            save_config(self.path, {"enabled": enabled, "modes": values})
            self.enabled, self.values = enabled, values
            self.warning = None
        except OSError:
            self.warning = "preferences"

    def view(self):
        return {
            "key": self.key,
            "name": self.name,
            "enabled": self.enabled,
            "saved": self.values.get(self.key),
            "warning": self.warning,
        }

    def edit(self, key, action):
        if key != self.key:
            raise AudioError("changed")
        if action == "forget" and key:
            self._save(self.enabled, {k: v for k, v in self.values.items() if k != key})
        elif action in ("pause", "enable"):
            self._save(action == "enable", self.values)
            if not self.enabled:
                self.release()
        else:
            raise AudioError("unsupported")

    def release(self):
        self.owner = self.baseline = None

    def selected(self, before, after, action):
        """Only a verified manual mode selection teaches a preference."""
        if self.owner != before.token:
            self.release()
        if action == "restore":
            if self.owner:
                self.owner = after.token
            return
        if not self.key or not self.enabled:
            return
        if not self.owner:
            self.baseline = before.mode
        self.owner = after.token
        self._save(True, {**self.values, self.key: after.mode})

    def needs_audio(self, key):
        return self.enabled and (self.owner is not None or key in self.values)

    def enter(self, pulse, key, name):
        """Use the previous mode only while the exact output is still ours."""
        if self.key == key:
            self.name = name
            return
        self.key, self.name = key, name
        if self.warning != "preferences":
            self.warning = None
        if not self.needs_audio(key):
            return
        owner, previous = self.owner, self.baseline
        self.release()
        try:
            output = discover(pulse)
            if not output.selected:
                return
            if owner and output.token != owner:
                # A manual system reroute or hotplug takes precedence.
                return
            target = self.values.get(key)
            if target and target not in output.profiles:
                target = None
                self.warning = "unsupported"
            mode = target or previous
            if mode and mode != output.mode:
                changed = Switcher(pulse).change(output.token, mode)
            else:
                changed = output
            if target:
                self.baseline = previous or output.mode
                self.owner = changed.token
        except AudioError as error:
            self.warning = str(error)
