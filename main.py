"""Decky API v1. The backend runs as the logged-in desktop user."""

import asyncio
import logging
import os
from pathlib import Path

from hdmi_audio import AudioError, Pulse, Switcher, discover, exclusive
from hdmi_receiver import receiver_status, resume_lock

logger = logging.getLogger("HDMI Audio")


class Plugin:
    def __init__(self):
        self._pulse = Pulse()
        self._lock = Path(f"/run/user/{os.getuid()}/decky-hdmi-audio.lock")

    def _status(self):
        try:
            return {"output": discover(self._pulse).status()}
        except AudioError as error:
            return {"error": str(error)}
        except Exception:
            logger.exception("Could not read HDMI status")
            return {"error": "pulse"}

    def _change(self, token, mode):
        try:
            with exclusive(self._lock, resume_lock()):
                output = Switcher(self._pulse).change(token, mode)
                return {"output": output.status()}
        except AudioError as error:
            return {**self._status(), "error": str(error)}
        except Exception:
            logger.exception("Could not switch HDMI audio")
            return {**self._status(), "error": "verify"}

    async def get_status(self):
        return await asyncio.to_thread(self._status)

    async def set_mode(self, token: str, mode: str):
        if not isinstance(token, str) or mode not in ("2.0", "5.1", "7.1", "restore"):
            return {"error": "unsupported"}
        return await asyncio.to_thread(self._change, token, mode)

    async def get_receiver(self, expected: str = ""):
        mode = expected if expected in ("2.0", "5.1", "7.1") else ""
        return await asyncio.to_thread(receiver_status, mode)
