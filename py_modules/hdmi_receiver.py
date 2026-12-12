"""Onkyo eISCP status and a separately confirmed, guarded ARC recovery."""

import ipaddress
import os
import re
import socket
import struct
import time
from contextlib import contextmanager
from pathlib import Path

from hdmi_audio import AudioError, discover
from hdmi_store import read_config, save_config


def settings_dir():
    return Path(
        os.environ.get("DECKY_PLUGIN_SETTINGS_DIR") or f"/run/user/{os.getuid()}/decky-hdmi-audio"
    )


def receiver_config():
    return read_config(settings_dir() / "receiver.json")


def lan_ip(value):
    address = ipaddress.IPv4Address(value)
    if any(
        address in ipaddress.ip_network(net)
        for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        return str(address)
    raise ValueError("Expected a local receiver")


class Reader:
    def __init__(self, sock):
        self.sock = sock
        self.buffer = bytearray()

    def query(self, code):
        if code not in ("IFA", "NRI"):
            raise ValueError("Unsupported query")
        return self._exchange(code, "QSTN")

    def check(self, code):
        if code not in ("PWR", "AMT", "SLI", "SLA", "ARC"):
            raise ValueError("Unsupported query")
        return self._exchange(code, "QSTN")

    def arc(self, enabled):
        expected = "01" if enabled else "00"
        self._exchange("ARC", expected)

    def _exchange(self, code, value):
        prefix = ("!1" + code).encode()
        payload = prefix + value.encode() + b"\r"
        self.sock.sendall(struct.pack(">4sIIB3x", b"ISCP", 16, len(payload), 1) + payload)
        limit = time.monotonic() + 1.6
        while time.monotonic() < limit:
            if len(self.buffer) >= 16:
                magic, size, length, version = struct.unpack_from(">4sIIB", self.buffer)
                if magic != b"ISCP" or size != 16 or version != 1 or not 1 <= length <= 65536:
                    raise ValueError("Invalid frame")
                if len(self.buffer) >= size + length:
                    data = self.buffer[size : size + length]
                    del self.buffer[: size + length]
                    if data.startswith(prefix):
                        reply = data[len(prefix) :].rstrip(b"\x1a\x19\x00\r\n").decode("utf-8")
                        if value == "QSTN" or value == reply:
                            return reply
                    continue
            packet = self.sock.recv(8192)
            if not packet:
                raise ConnectionError("Receiver closed the connection")
            self.buffer.extend(packet)
        raise TimeoutError("Receiver query timed out")


def parse_info(value):
    fields = [part.strip()[:64] for part in value.split(",")]
    if len(fields) < 6:
        return {"state": "no_signal"}
    state = "no_signal" if fields[1].lower() in ("", "---", "n/a", "unknown") else "ok"
    return dict(
        state=state,
        source=fields[0],
        codec=fields[1],
        rate=fields[2],
        channels=fields[3],
        listening=fields[4],
        speakers=fields[5],
    )


def matches(config, xml):
    for key, tag in (("receiver_model", "model"), ("receiver_mac", "macaddress")):
        if not config.get(key):
            continue
        match = re.search(rf"<{tag}>([^<]*)</{tag}>", xml)
        if not match:
            return False
        observed = match[1].strip()
        expected = config[key]
        if key == "receiver_mac":
            observed = re.sub("[:-]", "", observed.upper())
            expected = re.sub("[:-]", "", expected.upper())
        if expected != observed:
            return False
    return True


def read_audio(reader, expected):
    # eARC may briefly return either N/A or the previous layout. Surface the
    # final real report even on a mismatch. Never invent an acknowledgement.
    info = parse_info(reader.query("IFA"))
    for _ in range(5):
        if not expected or (info["state"] == "ok" and info["channels"].startswith(expected)):
            break
        time.sleep(0.65)
        info = parse_info(reader.query("IFA"))
    return info


def receiver_status(expected=""):
    try:
        config = receiver_config()
        if not config or config.get("enabled") is False:
            return {"state": "off"}
        address = lan_ip(config.get("receiver_ip", ""))
        with socket.create_connection((address, 60128), timeout=1.2) as sock:
            sock.settimeout(1.6)
            reader = Reader(sock)
            if config.get("receiver_model") or config.get("receiver_mac"):
                if not matches(config, reader.query("NRI")):
                    return {"state": "mismatch"}
            return read_audio(reader, expected)
    except (OSError, ValueError, TypeError, AttributeError):
        return {"state": "offline"}


def pairing():
    try:
        cfg = receiver_config()
        if not cfg or cfg.get("enabled") is False:
            return {}
        return {
            "ip": lan_ip(cfg.get("receiver_ip", "")),
            "model": cfg.get("receiver_model", ""),
            "recoverable": can_recover(cfg),
            "pending": bool(read_config(settings_dir() / "arc.json").get("pending")),
        }
    except (OSError, ValueError, TypeError):
        return {}


def can_recover(cfg):
    return cfg.get("receiver_model") == "TX-RZ50" and bool(
        re.fullmatch("[0-9A-F]{12}", cfg.get("receiver_mac") or "")
    )


@contextmanager
def connection(cfg):
    with socket.create_connection((lan_ip(cfg["receiver_ip"]), 60128), timeout=1.5) as sock:
        sock.settimeout(1.6)
        reader = Reader(sock)
        xml = reader.query("NRI")
        if not matches(cfg, xml):
            raise AudioError("mismatch")
        yield reader, xml


def pair(ip):
    if not isinstance(ip, str):
        raise AudioError("unsupported")
    if read_config(settings_dir() / "arc.json").get("pending"):
        raise AudioError("pending_arc")
    cfg = {}
    if ip.strip():
        try:
            cfg["receiver_ip"] = lan_ip(ip.strip())
            with connection(cfg) as (_, xml):
                model = re.search(r"<model>([^<]{1,64})</model>", xml)
                mac = re.search(r"<macaddress>([a-fA-F0-9:-]+)</macaddress>", xml)
                if not model or not mac:
                    raise AudioError("mismatch")
                cfg["receiver_model"] = model[1].strip()
                cfg["receiver_mac"] = re.sub("[:-]", "", mac[1].upper())
                if not re.fullmatch("[0-9A-F]{12}", cfg["receiver_mac"]):
                    raise AudioError("mismatch")
        except (ValueError, OSError) as exc:
            raise AudioError("pair_failed") from exc
    save_config(settings_dir() / "receiver.json", cfg)


def active_pcm(output):
    props = output.sink.get("properties", {})
    card, device = str(props.get("alsa.card", "")), str(props.get("alsa.device", ""))
    if not (card.isdecimal() and device.isdecimal()):
        return False
    try:
        return (
            re.search(
                r"state:\s*RUNNING",
                Path(f"/proc/asound/card{card}/pcm{device}p/sub0/status").read_text(),
            )
            is not None
        )
    except OSError:
        return False


def healthy(reader):
    audio = parse_info(reader.query("IFA"))
    return audio.get("source", "").casefold() in ("arc", "earc") and audio["state"] == "ok"


def allow_reset(reader, output):
    # These status codes were validated for the TX-RZ50 TV/eARC input.
    return active_pcm(output) and all(
        reader.check(k) == v
        for k, v in [("PWR", "01"), ("AMT", "00"), ("SLI", "12"), ("SLA", "07"), ("ARC", "01")]
    )


def reenable(reader, cfg, guard, history):
    try:
        reader.arc(True)
    except (OSError, ValueError):
        with connection(cfg) as (again, _):
            again.arc(True)
    history.pop("pending", None)
    save_config(guard, history)


def recover(pulse, token):
    """Only called from the explicit Recover AV confirmation."""
    cfg = receiver_config()
    if not can_recover(cfg):
        return "unsupported"
    guard = settings_dir() / "arc.json"
    history = read_config(guard)
    with connection(cfg) as (reader, _):
        if history.get("pending"):
            if history["pending"] != cfg["receiver_mac"]:
                raise AudioError("mismatch")
            reenable(reader, cfg, guard, history)
            return "reenabled"
        output = discover(pulse)
        if not output.selected or output.token != token:
            return "changed"
        pulse.prime(output.sink)
        for attempt in range(4):
            if healthy(reader):
                return "healthy"
            current = discover(pulse)
            if current.token != token or not allow_reset(reader, current):
                return "skipped"
            if attempt < 3:
                time.sleep(1)
        now = time.time()
        recent = [t for t in history.get("times", []) if now - t < 600]
        if len(recent) >= 2 or (recent and now - max(recent) < 120):
            return "limited"
        history = {"times": recent + [now], "pending": cfg["receiver_mac"]}
        save_config(guard, history)
        try:
            reader.arc(False)
            time.sleep(2)
        finally:
            reenable(reader, cfg, guard, history)
    with connection(cfg) as (reader, _):
        for _ in range(12):
            if healthy(reader):
                return "repaired"
            time.sleep(1)
    return "failed"
