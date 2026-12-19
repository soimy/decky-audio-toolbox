"""Output selection and HDMI profiles on a user's PulseAudio-compatible server."""

import fcntl
import hashlib
import json
import os
import re
import subprocess
import time
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path

INVALID_STATE = (KeyError, TypeError, ValueError, IndexError, AttributeError)

PROFILES = {"2.0": "stereo", "5.1": "surround", "7.1": "surround71"}
CHANNELS = {"2.0": 2, "5.1": 6, "7.1": 8}
# Some filter chains omit node.virtual in the PulseAudio view.
VIRTUAL_OUTPUT_NAMES = {
    "auto_null",
    "input.virtual-sink",
    "input.virtual-surround-sound",
    "input.vss-filter",
    "Virtual Surround Sound",
}


def is_virtual_output(name, props):
    return (
        name in VIRTUAL_OUTPUT_NAMES
        or str(props.get("node.virtual")).lower() in ("true", "1", "yes")
        or props.get("device.class") == "filter"
    )


class AudioError(Exception):
    """Short, translatable failure code for the panel."""


def audio_env():
    # Decky's Python process inherits the loader's environment, not the
    # desktop shell's. Keep its library paths away from the system pactl.
    return {
        "PATH": "/usr/bin:/bin",
        "HOME": str(Path.home()),
        "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}",
        "LC_ALL": "C",
    }


class Pulse:
    def run(self, *args):
        try:
            result = subprocess.run(
                ["pactl", *args],
                env=audio_env(),
                capture_output=True,
                encoding="utf-8",
                timeout=2,
                check=True,
            )
            return result.stdout.strip()
        except FileNotFoundError as exc:
            raise AudioError("no_pactl") from exc
        except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
            raise AudioError("pulse") from exc

    def prime(self, sink):
        # A suspended sink can report the new layout before ALSA has even
        # opened. A bounded zero-only stream lets the AVR lock while idle.
        if sink.get("state") != "SUSPENDED":
            return
        count = len(channels(sink))
        try:
            subprocess.run(
                [
                    "pacat",
                    "--playback",
                    "--raw",
                    "--format=s16le",
                    "--rate=48000",
                    "--latency-msec=50",
                    f"--channels={count}",
                    "--client-name=Audio Toolbox",
                    "--stream-name=Silent handshake",
                    "--device=" + sink["name"],
                    "--channel-map=" + sink["channel_map"],
                ],
                input=bytes(12000 * 2 * count),
                env=audio_env(),
                capture_output=True,
                timeout=2,
                check=True,
            )
        except (OSError, subprocess.SubprocessError):
            # Selecting the profile remains useful without pacat. Real
            # playback will start the hardware when the application resumes.
            pass

    def items(self, kind):
        try:
            items = json.loads(self.run("--format=json", "list", kind))
        except ValueError as exc:
            raise AudioError("pulse") from exc
        if not isinstance(items, list):
            raise AudioError("pulse")
        return items


@dataclass
class Output:
    card: str
    port: str
    monitor: str
    profiles: dict
    mode: str
    sink: dict
    default: str

    @property
    def selected(self):
        return self.sink["name"] == self.default

    @property
    def token(self):
        # Reject clicks made against a stale panel after hotplug or a reroute.
        key = [self.card, self.port, self.monitor, self.sink["index"], self.mode, self.default]
        return hashlib.sha256(json.dumps(key).encode()).hexdigest()[:24]

    def status(self):
        return {
            "token": self.token,
            "monitor": self.monitor,
            "port": self.port,
            "mode": self.mode,
            "modes": list(self.profiles),
            "selected": self.selected,
            "muted": self.sink["mute"],
            "format": self.sink["sample_specification"],
        }


def profiles_for(card, port):
    # Use the set attached to this actual port, never guess the PCI address,
    # connector suffix or select an encoded AC3/IEC61937 profile.
    names = {}
    for mode, label in PROFILES.items():
        for name in port.get("profiles", []):
            if not re.fullmatch(rf"output:hdmi-{label}(?:-extra\d+)?", name):
                continue
            profile = card["profiles"].get(name)
            if profile and profile.get("available") not in (False, "no", "unavailable"):
                names[mode] = name
    return names


def connected(card, port_name):
    port = card.get("ports", {}).get(port_name)
    if not port or port.get("availability") in ("not available", "unavailable", "no", False):
        return None
    if not port_name.startswith("hdmi-output-") and port.get("type") != "HDMI":
        return None
    return port


def display(port):
    return port.get("properties", {}).get("device.product.name") or port["description"]


@dataclass
class Device:
    sink: dict
    default: str
    hdmi: Output | None

    @property
    def selected(self):
        return self.sink["name"] == self.default

    @property
    def identity(self):
        return (
            self.sink["name"],
            self.sink["index"],
            self.sink.get("properties", {}).get("object.serial"),
            self.sink.get("active_port"),
        )

    @property
    def token(self):
        key = [self.identity, self.default]
        return hashlib.sha256(json.dumps(key).encode()).hexdigest()[:24]

    @property
    def kind(self):
        return "hdmi" if self.hdmi else device_kind(self.sink, active_port(self.sink))

    @property
    def serial(self):
        return str(self.sink.get("properties", {}).get("object.serial") or "")

    def status(self):
        sink = self.sink
        props = sink.get("properties", {})
        label = (
            self.hdmi.monitor
            if self.hdmi
            else (props.get("node.nick") or sink.get("description") or sink["name"])
        )
        return {
            "token": self.token,
            "serial": self.serial,
            "label": label,
            "kind": self.kind,
            "selected": self.selected,
            "muted": sink["mute"],
            "format": sink["sample_specification"],
            "channels": len(channels(sink)),
        }


def active_port(sink):
    return next((p for p in sink.get("ports", []) if p.get("name") == sink.get("active_port")), {})


def device_kind(sink, port):
    props = sink.get("properties", {})
    if is_virtual_output(sink["name"], props):
        return "other"
    route = " ".join(
        str(v or "")
        for v in (sink.get("active_port"), port.get("type"), props.get("device.profile.name"))
    ).lower()
    if "hdmi" in route or "displayport" in route:
        return "hdmi"
    if re.search(r"spdif|iec958", route):
        return "digital"
    if re.search(r"speaker|line.?out", route):
        return "speaker"
    if re.search(r"headphone|headset|earpiece", route):
        return "headphones"
    form = str(props.get("device.form_factor", "")).lower()
    if form in ("speaker", "hifi", "soundbar"):
        return "speaker"
    labels = " ".join(
        str(v or "")
        for v in (
            form,
            props.get("device.icon_name"),
            props.get("node.nick"),
            props.get("device.product.name"),
            port.get("description"),
            sink.get("description"),
        )
    )
    if re.search(r"headphone|headset|earbud|earphone|airpods|耳机", labels, re.I):
        return "headphones"
    return "other"


def current_output(pulse, sinks):
    """Resolve the active port, including changes on the same ALSA node."""
    default = pulse.run("get-default-sink")
    sink = next((s for s in sinks if s["name"] == default), None)
    if not sink:
        raise AudioError("changed")
    return Device(sink, default, None)


def audio_devices(pulse):
    """Use one snapshot for the default, the device list and the HDMI controls."""
    cards = {card["name"]: card for card in pulse.items("cards")}
    default = pulse.run("get-default-sink")
    devices = []
    for sink in pulse.items("sinks"):
        props = sink.get("properties", {})
        if is_virtual_output(sink["name"], props):
            # Show an external default so the user can switch away from it.
            if sink["name"] == default:
                devices.append(Device(sink, default, None))
            continue
        if sink["name"] != default:
            if active_port(sink).get("availability") in (
                "not available",
                "unavailable",
                "no",
                False,
            ):
                continue
        card = cards.get(props.get("device.name"))
        port_name = sink.get("active_port") or ""
        port = connected(card, port_name) if card else None
        hdmi = None
        if port:
            profiles = profiles_for(card, port)
            mode = next((m for m, p in profiles.items() if p == card["active_profile"]), None)
            if mode:
                hdmi = Output(card["name"], port_name, display(port), profiles, mode, sink, default)
        devices.append(Device(sink, default, hdmi))
    return devices


def select_device(pulse, token):
    devices = audio_devices(pulse)
    target = next((d for d in devices if d.token == token), None)
    if not target:
        raise AudioError("changed")
    if target.selected:
        return False
    # Let the session manager follow the new default. Explicitly pinned streams,
    # per-device volumes and existing card profiles belong to their owners.
    pulse.run("set-default-sink", target.sink["name"])
    if not any(d.selected and d.identity == target.identity for d in audio_devices(pulse)):
        raise AudioError("verify")
    return True


def discover(pulse):
    candidates = [d.hdmi for d in audio_devices(pulse) if d.hdmi]
    for out in candidates:
        if out.selected:
            return out
    if len(candidates) != 1:
        raise AudioError("ambiguous" if candidates else "no_hdmi")
    return candidates[0]


@contextmanager
def exclusive(lock_path, peer_lock=None):
    """Cooperate with repeat clicks and an optional system resume helper."""
    with ExitStack() as handles:
        try:
            locks = [handles.enter_context(lock_path.open("a", encoding="utf-8"))]
            if peer_lock and peer_lock.is_file():
                locks.append(handles.enter_context(peer_lock.open("r", encoding="utf-8")))
            for handle in locks:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise AudioError("busy") from exc
        except OSError as exc:
            raise AudioError("lock") from exc
        yield


def channels(sink):
    return [c.strip() for c in sink["channel_map"].split(",")]


def levels(sink):
    return {name: int(sink["volume"][name]["value"]) for name in channels(sink)}


def check_levels(sink, target, mute):
    actual = list(levels(sink).values())
    return (
        sink["mute"] == mute
        and len(target) == len(actual)
        and all(abs(a - b) <= 2 for a, b in zip(actual, target))
    )


def routed_inputs(pulse, old_index):
    # Only streams routed to this HDMI output when the button was pressed.
    return {
        stream["index"]: stream["properties"]["object.serial"]
        for stream in pulse.items("sink-inputs")
        if stream.get("sink") == old_index and stream.get("properties", {}).get("object.serial")
    }


class Switcher:
    def __init__(self, pulse, timeout=3.0):
        self.pulse = pulse
        self.timeout = timeout

    def _wait(self, old, mode):
        deadline = time.monotonic() + self.timeout
        while True:
            for s in self.pulse.items("sinks"):
                props = s.get("properties", {})
                if (
                    props.get("device.name") == old.card
                    and s.get("active_port") == old.port
                    and props.get("device.profile.name")
                    == old.profiles[mode].removeprefix("output:")
                    and len(channels(s)) == CHANNELS[mode]
                ):
                    if (
                        props.get("alsa.name")
                        and old.sink["properties"].get("alsa.name") != props["alsa.name"]
                    ):
                        raise AudioError("changed")
                    return s
            if time.monotonic() >= deadline:
                raise AudioError("timeout")
            time.sleep(0.12)

    def _apply(self, old, mode, streams, prime=True):
        sink = self._wait(old, mode)
        name = sink["name"]
        source = levels(old.sink)
        target = [source.get(c, min(source.values())) for c in channels(sink)]
        mute = old.sink["mute"]
        if mute and not sink["mute"]:
            self.pulse.run("set-sink-mute", name, "1")
        if list(levels(sink).values()) != target:
            self.pulse.run("set-sink-volume", name, *map(str, target))
        if self.pulse.run("get-default-sink") != name:
            self.pulse.run("set-default-sink", name)
        if not mute and sink["mute"]:
            self.pulse.run("set-sink-mute", name, "0")

        if streams:
            for stream in self.pulse.items("sink-inputs"):
                idx = stream["index"]
                if (
                    idx in streams
                    and stream["properties"].get("object.serial") == streams[idx]
                    and stream["sink"] != sink["index"]
                ):
                    try:
                        self.pulse.run("move-sink-input", str(idx), name)
                    except AudioError:
                        # A stream may end between enumeration and move.
                        if any(
                            item["index"] == idx
                            and item.get("sink") != sink["index"]
                            and item["properties"].get("object.serial") == streams[idx]
                            for item in self.pulse.items("sink-inputs")
                        ):
                            raise

        new = discover(self.pulse)
        if (
            not new.selected
            or (new.card, new.port, new.monitor, new.mode)
            != (old.card, old.port, old.monitor, mode)
            or not check_levels(new.sink, target, mute)
        ):
            raise AudioError("verify")
        if prime:
            self.pulse.prime(new.sink)
        return new

    def _rollback(self, old, mode, streams):
        card = next((c for c in self.pulse.items("cards") if c["name"] == old.card), None)
        port = connected(card, old.port) if card else None
        if (
            not port
            or display(port) != old.monitor
            or card["active_profile"] not in (old.profiles[mode], old.profiles[old.mode])
            or profiles_for(card, port).get(old.mode) != old.profiles[old.mode]
        ):
            raise AudioError("changed")
        if card["active_profile"] != old.profiles[old.mode]:
            self.pulse.run("set-card-profile", old.card, old.profiles[old.mode])
        self._apply(old, old.mode, streams)

    def change(self, token, mode):
        old = discover(self.pulse)
        if old.token != token:
            raise AudioError("changed")
        if mode == "restore" and not old.selected:
            # Restore an existing HDMI default explicitly, without redirecting
            # streams on other outputs or changing the receiver's ARC settings.
            self.pulse.run("set-default-sink", old.sink["name"])
            new = discover(self.pulse)
            if not new.selected or new.sink["name"] != old.sink["name"]:
                raise AudioError("verify")
            self.pulse.prime(new.sink)
            return new
        reopen = mode == "restore"
        if reopen:
            # Reopen the PCM device by visiting one other mode on this port.
            # No power, input-selection, or ARC commands are sent to the AVR.
            mode = next((m for m in old.profiles if m != old.mode), None)
        if mode not in old.profiles:
            raise AudioError("unsupported")
        if not old.selected:
            raise AudioError("not_default")
        if old.mode == mode:
            return old
        # Refuse to start a transaction with an incomplete volume snapshot.
        levels(old.sink)
        streams = routed_inputs(self.pulse, old.sink["index"])
        try:
            self.pulse.run("set-card-profile", old.card, old.profiles[mode])
            new = self._apply(old, mode, streams, prime=not reopen)
            if reopen:
                time.sleep(0.45)
                if discover(self.pulse).token != new.token:
                    raise AudioError("changed")
                self.pulse.run("set-card-profile", old.card, old.profiles[old.mode])
                return self._apply(old, old.mode, streams)
            return new
        except (AudioError, *INVALID_STATE) as error:
            try:
                self._rollback(old, mode, streams)
            except (AudioError, *INVALID_STATE) as recovery:
                raise AudioError("rollback_failed") from recovery
            raise AudioError("rolled_back") from error
