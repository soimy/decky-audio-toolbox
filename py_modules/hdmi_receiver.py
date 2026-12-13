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

PORT = 60128
END = b"\x1a\x19\x00\r\n"


def settings_dir():
    return Path(
        os.environ.get("DECKY_PLUGIN_SETTINGS_DIR") or f"/run/user/{os.getuid()}/decky-audio-toolbox"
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


def frame(payload):
    return struct.pack(">4sIIB3x", b"ISCP", 16, len(payload), 1) + payload


def frame_size(data):
    if len(data) < 16:
        raise ValueError("Incomplete header")
    magic, size, length, version = struct.unpack_from(">4sIIB", data)
    if magic != b"ISCP" or size != 16 or version != 1 or not 1 <= length <= 65536:
        raise ValueError("Invalid frame")
    return size + length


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
        self.sock.sendall(frame(payload))
        limit = time.monotonic() + 1.6
        while time.monotonic() < limit:
            if len(self.buffer) >= 16:
                size = frame_size(self.buffer)
                if len(self.buffer) >= size:
                    data = self.buffer[16:size]
                    del self.buffer[:size]
                    if data.startswith(prefix):
                        reply = data[len(prefix) :].rstrip(END).decode("utf-8")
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


def normalize_mac(value):
    return re.sub("[:-]", "", value.strip().upper())


def parse_ecn(data):
    size = frame_size(data)
    # The TX-RZ50 pads the datagram with zeroes after the declared frame.
    if size > len(data) or data[size:].strip(b"\x00"):
        raise ValueError("Invalid ECN datagram")
    match = re.fullmatch(
        rb"!1ECN([A-Za-z0-9][A-Za-z0-9 ._+-]{0,63})/60128/[A-Za-z0-9]{2}/([0-9a-fA-F]{12})",
        data[16:size].rstrip(END),
    )
    if not match:
        raise AudioError("mismatch")
    return {
        "receiver_model": match[1].decode("ascii").strip(),
        "receiver_mac": match[2].decode("ascii").upper(),
        "receiver_read_only": True,
    }


def ecn_identity(address):
    # Pairing and normal refresh only query the specified receiver.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(1.0)
        sock.connect((address, PORT))
        sock.send(frame(b"!xECNQSTN\r"))
        return parse_ecn(sock.recv(4096))


def discover_receivers():
    """An explicit LAN search suggests addresses. Only pair() can save one."""
    found = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(frame(b"!xECNQSTN\r"), ("255.255.255.255", PORT))
        deadline = time.monotonic() + 1.6
        for _ in range(64):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            sock.settimeout(remaining)
            try:
                data, (address, port) = sock.recvfrom(4096)
            except TimeoutError:
                break
            if port != PORT:
                continue
            try:
                ip = lan_ip(address)
                found[ip] = parse_ecn(data)["receiver_model"]
            except (ValueError, AudioError):
                continue
    return [{"ip": ip, "model": found[ip]} for ip in sorted(found, key=ipaddress.IPv4Address)]


def identity(reader, cfg, allow_ecn):
    prefer_ecn = allow_ecn and cfg.get("receiver_read_only")
    if prefer_ecn:
        try:
            return ecn_identity(cfg["receiver_ip"])
        except (TimeoutError, ConnectionRefusedError):
            # After a restart TCP identity may be available before UDP discovery.
            # A read never changes the saved permission to control ARC.
            pass
    try:
        xml = reader.query("NRI")
    except TimeoutError:
        # Never downgrade a mismatched, malformed or incomplete identity.
        if not allow_ecn or prefer_ecn or reader.buffer:
            raise
        return ecn_identity(cfg["receiver_ip"])
    model = re.search(r"<model>([^<]{1,64})</model>", xml)
    mac = re.search(r"<macaddress>([^<]+)</macaddress>", xml)
    if not model or not model[1].strip() or not mac:
        raise AudioError("mismatch")
    address = normalize_mac(mac[1])
    if not re.fullmatch("[0-9A-F]{12}", address):
        raise AudioError("mismatch")
    return {"receiver_model": model[1].strip(), "receiver_mac": address}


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
        with connection(config, allow_ecn=True) as (reader, device):
            info = read_audio(reader, expected)
            if config.get("receiver_read_only") or device.get("receiver_read_only"):
                info["readOnly"] = True
            return info
    except AudioError:
        return {"state": "mismatch"}
    except TimeoutError:
        return {"state": "offline", "reason": "receiver_timeout"}
    except ConnectionRefusedError:
        return {"state": "offline", "reason": "receiver_refused"}
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        return {"state": "offline"}


def pairing():
    try:
        cfg = receiver_config()
        if not cfg or cfg.get("enabled") is False:
            return {}
        return {
            "ip": lan_ip(cfg.get("receiver_ip", "")),
            "model": cfg.get("receiver_model", ""),
            "readOnly": bool(cfg.get("receiver_read_only")),
            "recoverable": can_recover(cfg),
            "pending": bool(read_config(settings_dir() / "arc.json").get("pending")),
        }
    except (OSError, ValueError, TypeError):
        return {}


def can_recover(cfg):
    if cfg.get("receiver_read_only"):
        return False
    return cfg.get("receiver_model") == "TX-RZ50" and bool(
        re.fullmatch("[0-9A-F]{12}", cfg.get("receiver_mac") or "")
    )


@contextmanager
def connection(cfg, *, allow_ecn=False):
    with socket.create_connection((lan_ip(cfg["receiver_ip"]), PORT), timeout=1.5) as sock:
        sock.settimeout(1.6)
        reader = Reader(sock)
        device = identity(reader, cfg, allow_ecn)
        if cfg.get("receiver_model") and cfg["receiver_model"] != device["receiver_model"]:
            raise AudioError("mismatch")
        if cfg.get("receiver_mac") and normalize_mac(cfg["receiver_mac"]) != device["receiver_mac"]:
            raise AudioError("mismatch")
        yield reader, device


def pair(ip):
    if not isinstance(ip, str):
        raise AudioError("unsupported")
    if read_config(settings_dir() / "arc.json").get("pending"):
        raise AudioError("pending_arc")
    cfg = {}
    if ip.strip():
        try:
            cfg["receiver_ip"] = lan_ip(ip.strip())
            with connection(cfg, allow_ecn=True) as (reader, device):
                if device.get("receiver_read_only"):
                    # UDP discovery alone doesn't establish a working TCP status channel.
                    reader.query("IFA")
                cfg.update(device)
        except TimeoutError as exc:
            raise AudioError("pair_timeout") from exc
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
