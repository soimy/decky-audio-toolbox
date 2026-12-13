"""Online AutoEq lookup. No disk cache, cookies, user queries or arbitrary URLs."""

import hashlib
import http.client
import re
import ssl
import threading
import time
from urllib.parse import quote, unquote

from hdmi_audio import AudioError

ROOT = "/jaakkopasanen/AutoEq/master/results/"
PAGE = 5
ALIASES = {"usb046d:0aba": "Logitech G PRO X LIGHTSPEED"}


def https_context():
    # Decky's bundled OpenSSL may look for certificates at its build-time paths.
    context = ssl.create_default_context()
    for bundle in (
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/ssl/cert.pem",
        "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
        "/etc/pki/tls/certs/ca-bundle.crt",
    ):
        try:
            context.load_verify_locations(cafile=bundle)
            break
        except OSError:
            continue
    return context


def fetch(relative, limit, etag=""):
    conn = http.client.HTTPSConnection(
        "raw.githubusercontent.com", timeout=7, context=https_context()
    )
    try:
        headers = {"User-Agent": "decky-audio-toolbox", "Cache-Control": "no-cache"}
        if etag:
            headers["If-None-Match"] = etag
        conn.request("GET", ROOT + relative, headers=headers)
        response = conn.getresponse()
        if response.status == 304 and etag:
            return None, etag
        if response.status != 200:
            raise AudioError("network")
        data = response.read(limit + 1)
        if len(data) > limit:
            raise AudioError("invalid_curve")
        return data.decode("utf-8-sig"), response.getheader("ETag", "")
    except ssl.SSLCertVerificationError as exc:
        raise AudioError("certificate") from exc
    except (OSError, http.client.HTTPException, UnicodeError) as exc:
        raise AudioError("network") from exc
    finally:
        conn.close()


def normalize(text):
    return re.sub(r"[\W_]+", "", text.casefold())


def parse_index(text):
    entries = {}
    for line in text.splitlines():
        if not line.startswith("- [") or "](./" not in line or ") by " not in line:
            continue
        directory = unquote(line.split("](./", 1)[1].rsplit(") by ", 1)[0])
        # Upstream INDEX has a known casing mismatch for this directory.
        if directory == "crinacle/711 in-ear/Samsung Galaxy Buds2 Pro (passive mode)":
            directory = directory.replace("(passive mode)", "(Passive mode)")
        parts = directory.split("/")
        if len(parts) != 3 or any(
            not p.replace("\u200b", "").isprintable() or p in ("", ".", "..") or len(p) > 250
            for p in parts
        ):
            continue
        source, rig, name = parts
        key = hashlib.sha256(directory.encode()).hexdigest()[:16]
        entries[key] = {"id": key, "name": name, "source": source, "rig": rig}
    if not entries:
        raise AudioError("network")
    return entries


def validate(raw):
    lines = raw.splitlines()
    if not 2 <= len(lines) <= 17:
        raise AudioError("invalid_curve")
    first = re.fullmatch(r"Preamp: (-?\d{1,2}(?:\.\d{1,5})?) dB", lines[0])
    if not first or not -30 <= float(first[1]) <= 0:
        raise AudioError("invalid_curve")
    for line in lines[1:]:
        match = re.fullmatch(
            r"Filter \d{1,2}: ON (?:LSC|HSC|PK) Fc (\d{1,5}(?:\.\d+)?) Hz Gain (-?\d{1,2}(?:\.\d+)?) dB Q (\d{1,2}(?:\.\d+)?)",
            line,
        )
        if not match or not (
            10 <= float(match[1]) <= 24000
            and abs(float(match[2])) <= 20
            and 0.05 <= float(match[3]) <= 30
        ):
            raise AudioError("invalid_curve")
    return first[1] + " dB"


def model_suffix(name, phrase):
    # "HD 600" and "HD600" should match Sennheiser HD 600 ahead of
    # Denon AH-D600. Preserve the leading word boundary when folding spaces.
    suffix = ""
    for word in reversed(re.findall(r"[^\W_]+", name.casefold())):
        suffix = word + suffix
        if len(suffix) >= len(phrase):
            return suffix == phrase
    return False


class Catalog:
    def __init__(self):
        self.entries = {}
        self.etag = ""
        self.checked = None
        self.lock = threading.Lock()

    def _refresh(self, force):
        if not force and self.checked is not None and time.monotonic() - self.checked < 300:
            return
        text, etag = fetch("INDEX.md", 4 * 1024 * 1024, self.etag)
        if text is not None:
            self.entries = parse_index(text)
            self.etag = etag
        self.checked = time.monotonic()

    def search(self, query, page, label, hardware, force=False):
        if (
            not isinstance(query, str)
            or len(query) > 96
            or type(page) is not int
            or not 0 <= page <= 5000
        ):
            raise AudioError("unsupported")
        with self.lock:
            self._refresh(force)
            entries = self.entries
        automatic = not query.strip()
        query = ALIASES.get(hardware.casefold(), label) if automatic else query.strip()
        phrase = normalize(query)
        tokens = [normalize(w) for w in query.split() if len(normalize(w)) >= 2]
        ranked = []
        for key, row in entries.items():
            name = normalize(row["name"])
            text = name + normalize(row["source"] + row["rig"])
            if name == phrase:
                tier = 0
            elif phrase and name.endswith(phrase) and model_suffix(row["name"], phrase):
                tier = 1
            elif phrase and name.startswith(phrase):
                tier = 2
            elif phrase and phrase in name:
                tier = 3
            elif automatic and len(name) >= 5 and name in phrase:
                tier = 4
            elif tokens and all(w in text for w in tokens):
                tier = 5
            elif automatic and any(
                len(w) >= 4 and any(c.isdigit() for c in w) and w in name for w in tokens
            ):
                tier = 6
            else:
                continue
            ranked.append(
                (
                    tier,
                    abs(len(name) - len(phrase)),
                    name,
                    row["source"] != "Rtings"
                    if automatic and hardware.casefold() in ALIASES
                    else False,
                    key,
                )
            )
        # Upstream puts its preferred measurement first for each model.
        ranked.sort(key=lambda item: item[:-1])
        return {
            "items": [entries[r[-1]] for r in ranked[page * PAGE : page * PAGE + PAGE]],
            "total": len(ranked),
            "count": len(entries),
        }

    def download(self, key):
        entry = self.entries.get(key)
        if not entry:
            raise AudioError("changed")
        parts = [entry["source"], entry["rig"], entry["name"], entry["name"] + " ParametricEQ.txt"]
        path = "/".join(quote(part, safe="") for part in parts)
        raw, _ = fetch(path, 8192)
        preamp = validate(raw)
        return {**entry, "preamp": preamp}, raw.encode("utf-8")
