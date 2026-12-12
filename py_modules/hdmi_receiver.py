"""Optional, read-only Onkyo eISCP audio information. No discovery or control."""

import ipaddress
import json
import os
import re
import socket
import struct
import subprocess
import time
from pathlib import Path

SYSTEM_CONFIG = Path("/etc/av-chain-control.json")


def read_config(path):
    if path is None or not path.is_file():
        return {}
    result = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(result, dict):
        raise ValueError("Invalid receiver configuration")
    return result


def resume_lock():
    try:
        folder = read_config(SYSTEM_CONFIG).get("state_dir")
        if folder and Path(folder).is_absolute():
            return Path(folder) / "restore.lock"
    except (OSError, TypeError, ValueError):
        pass
    return None


def receiver_config():
    folder = os.environ.get("DECKY_PLUGIN_SETTINGS_DIR")
    path = Path(folder) / "receiver.json" if folder else None
    if path and path.is_file():
        return read_config(path)
    return read_config(SYSTEM_CONFIG)


def lan_ip(value):
    address = ipaddress.IPv4Address(value)
    if any(
        address in ipaddress.ip_network(net)
        for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        return str(address)
    raise ValueError("Expected a local receiver")


def address_for(config):
    # Prefer an explicitly configured LAN address. The system integration
    # may also provide a hostname and a last-known address.
    if config.get("receiver_ip"):
        return lan_ip(config["receiver_ip"])
    hostname = config.get("receiver_host")
    if hostname and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]{0,252}", hostname):
        try:
            result = subprocess.run(
                ["getent", "ahostsv4", hostname],
                timeout=1,
                capture_output=True,
                encoding="ascii",
                check=True,
                env={"PATH": "/usr/bin:/bin"},
            )
            return lan_ip(result.stdout.split()[0])
        except (OSError, IndexError, ValueError, subprocess.SubprocessError):
            pass
    return lan_ip(config.get("receiver_fallback_ip", ""))


class Reader:
    def __init__(self, sock):
        self.sock = sock
        self.buffer = bytearray()

    def query(self, code):
        if code not in ("IFA", "NRI"):
            raise ValueError("Unsupported query")
        prefix = ("!1" + code).encode()
        payload = prefix + b"QSTN\r"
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
                        return data[len(prefix) :].rstrip(b"\x1a\x19\x00\r\n").decode("utf-8")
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
        address = address_for(config)
        with socket.create_connection((address, 60128), timeout=1.2) as sock:
            sock.settimeout(1.6)
            reader = Reader(sock)
            if config.get("receiver_model") or config.get("receiver_mac"):
                if not matches(config, reader.query("NRI")):
                    return {"state": "mismatch"}
            return read_audio(reader, expected)
    except (OSError, ValueError, TypeError, AttributeError):
        return {"state": "offline"}
