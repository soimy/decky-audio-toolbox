"""Individual stereo PipeWire outputs. Save only curves the user applies."""

import hashlib
import json
import re
import subprocess

from hdmi_audio import AudioError, audio_env, is_virtual_output
from hdmi_catalog import Catalog, validate
from hdmi_store import read_config, save, save_config


def pw_command(*args):
    try:
        result = subprocess.run(
            args, env=audio_env(), capture_output=True, encoding="utf-8", check=True, timeout=4
        )
        if args[0] == "pw-cli" and "error" in result.stderr.lower():
            raise AudioError("eq_failed")
        return result.stdout
    except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
        raise AudioError("eq_failed") from exc


def outputs(objects):
    found = {}
    duplicates = set()
    for obj in objects:
        if obj.get("type") != "PipeWire:Interface:Node":
            continue
        info = obj.get("info", {})
        p = info.get("props", {})
        name = p.get("node.name", "")
        if p.get("media.class") != "Audio/Sink" or str(p.get("audio.channels")) != "2":
            continue
        if is_virtual_output(name, p):
            continue
        if p.get("device.api") not in ("alsa", "bluez5", "bluez") or not name.startswith(
            ("alsa_output.", "bluez_output.")
        ):
            continue
        if re.search(
            "hdmi|iec958|spdif|displayport|pro-audio",
            name + str(p.get("device.profile.name", "")) + str(p.get("api.alsa.path", "")),
            re.I,
        ):
            continue
        tag = str(p.get("alsa.components", ""))
        label = (
            p.get("device.product.name") or p.get("node.description") or p.get("node.nick") or name
        )
        label = re.sub(r" (Analog Stereo|Stereo|A2DP Sink)$", "", label, flags=re.I)
        serial = p.get("object.serial")
        if not serial:
            continue
        key = hashlib.sha256((name + "|" + tag).encode()).hexdigest()[:24]
        if key in found:
            duplicates.add(key)
        properties = info.get("params", {})
        supported = any(
            prop.get("name") == "audioconvert.filter-graph.N"
            for prop in properties.get("PropInfo", [])
        )
        for prop in properties.get("Props", []):
            params = prop.get("params", [])
            if isinstance(params, list) and dict(zip(params[::2], params[1::2])).get(
                "audioconvert.filter-graph.disable"
            ):
                supported = False
        found[key] = {
            "id": key,
            "label": label,
            "target": str(int(obj["id"])),
            "serial": str(serial),
            "hardware": tag,
            "supported": supported,
            "running": info.get("state") == "running",
        }
    return {k: v for k, v in found.items() if k not in duplicates}


def devices():
    try:
        return outputs(json.loads(pw_command("pw-dump")))
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise AudioError("eq_failed") from exc


class Equalizer:
    def __init__(self, folder, selected_headphones):
        self.folder = folder
        self.selected_headphones = selected_headphones
        self.file = folder / "equalizers.json"
        self.curves = folder / "curves"
        self.catalog = Catalog()
        self.applied = {}
        self.bypassed = {}
        self.last_output = None
        self.error = None
        try:
            data = read_config(self.file)
            self.saved = {
                k: v
                for k, v in data.items()
                if isinstance(v, dict)
                and isinstance(v.get("enabled"), bool)
                and isinstance(v.get("preset"), dict)
                and re.fullmatch("[a-f0-9]{64}", str(v.get("digest", "")))
            }
        except (OSError, ValueError):
            self.saved = {}
            self.error = "preferences"

    def search(self, key, query, page, force):
        if not isinstance(key, str):
            raise AudioError("unsupported")
        device = devices().get(key)
        if not device:
            raise AudioError("changed")
        return self.catalog.search(query, page, device["label"], device["hardware"], force)

    def status(self):
        try:
            items = []
            for key, d in devices().items():
                value = self.saved.get(key)
                active = self.applied.get(key) == d["serial"]
                items.append(
                    {
                        "id": key,
                        "serial": d["serial"],
                        "label": d["label"],
                        "running": d["running"],
                        "supported": d["supported"],
                        "preset": value["preset"] if value else None,
                        "enabled": active
                        if value
                        else (False if self.bypassed.get(key) == d["serial"] else None),
                    }
                )
            return {"devices": items, "error": self.error}
        except (AudioError, ValueError, OSError):
            return {"devices": [], "error": "eq_failed"}

    def _apply(self, d, value, *, detaching=False):
        if not d["supported"]:
            raise AudioError("eq_unsupported")
        graph = ""
        if value and value["enabled"]:
            path = self.curves / (value["digest"] + ".txt")
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != value["digest"]:
                raise AudioError("invalid_curve")
            validate(raw.decode("utf-8"))
            graph = json.dumps(
                {
                    "nodes": [
                        {
                            "type": "builtin",
                            "name": "decky_autoeq",
                            "label": "param_eq",
                            "config": {"filename": str(path)},
                        }
                    ],
                    "inputs": ["decky_autoeq:In 1", "decky_autoeq:In 2"],
                    "outputs": ["decky_autoeq:Out 1", "decky_autoeq:Out 2"],
                }
            )
        # Recheck identity after writing the curve. Node numbers can be reused.
        now = devices().get(d["id"])
        if (
            not now
            or now["serial"] != d["serial"]
            or now["target"] != d["target"]
            or not now["supported"]
            or (not detaching and self.selected_headphones() != d["serial"])
        ):
            raise AudioError("changed")
        payload = json.dumps({"params": ["audioconvert.filter-graph.0", graph]})
        pw_command("pw-cli", "set-param", d["target"], "Props", payload)
        if graph:
            self.applied[d["id"]] = d["serial"]
        else:
            self.applied.pop(d["id"], None)

    def _prune(self, digest):
        if digest and not any(v["digest"] == digest for v in self.saved.values()):
            (self.curves / (digest + ".txt")).unlink(missing_ok=True)

    def set(self, key, serial, profile, action):
        if action not in ("load", "on", "off", "forget") or not all(
            isinstance(s, str) for s in (key, serial, profile)
        ):
            raise AudioError("unsupported")
        d = devices().get(key)
        if not d or d["serial"] != serial or self.selected_headphones() != serial:
            raise AudioError("changed")
        if not d["supported"]:
            raise AudioError("eq_unsupported")
        previous = self.saved.get(key)
        values = dict(self.saved)
        if action == "load":
            preset, raw = self.catalog.download(profile)
            digest = hashlib.sha256(raw).hexdigest()
            values[key] = {"enabled": True, "preset": preset, "digest": digest}
            save(self.curves / (digest + ".txt"), raw)
        elif action == "forget":
            if not previous:
                raise AudioError("changed")
            del values[key]
        elif previous:
            values[key] = {**previous, "enabled": action == "on"}
        elif action == "on":
            raise AudioError("unsupported")
        try:
            self._apply(d, values.get(key))
            try:
                save_config(self.file, values)
            except OSError:
                self._apply(d, previous)
                raise
        except (AudioError, ValueError, OSError):
            if action == "load":
                self._prune(digest)
            raise
        self.saved = values
        self.last_output = None
        if key not in values:
            self.bypassed[key] = serial
        else:
            self.bypassed.pop(key, None)
        if previous:
            self._prune(previous["digest"])
        self.error = None

    def refresh(self, *, unload=False):
        # Preferences belong to devices. The live filter belongs only to the
        # selected headphone port, even on a combined speaker/headphone node.
        if not self.applied and not any(v["enabled"] for v in self.saved.values()):
            return False
        changed = False
        try:
            selected = "" if unload else self.selected_headphones()
            if selected == self.last_output and not self.error:
                return False
            nodes = devices()
            for key, serial in list(self.applied.items()):
                if serial == selected:
                    continue
                node = nodes.get(key)
                if node and node["serial"] == serial:
                    self._apply(node, None, detaching=True)
                else:
                    # The old device vanished. Never clear a replacement's slot.
                    del self.applied[key]
                changed = True
            for key, value in self.saved.items():
                node = nodes.get(key)
                if (
                    not value["enabled"]
                    or not node
                    or node["serial"] != selected
                    or self.applied.get(key) == selected
                ):
                    continue
                self._apply(node, value)
                changed = True
            self.last_output = selected
            self.error = None
        except (AudioError, ValueError, OSError):
            self.error = "eq_failed"
        return changed
