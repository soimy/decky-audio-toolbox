"""Decky API v1. The backend runs as the logged-in desktop user."""

import asyncio
import logging
import os
from pathlib import Path

from hdmi_audio import (
    AudioError,
    Pulse,
    Switcher,
    audio_devices,
    current_output,
    discover,
    exclusive,
    select_device,
)
from hdmi_eq import Equalizer
from hdmi_preferences import AppModes, identify
from hdmi_receiver import discover_receivers, pair, pairing, receiver_status, recover, settings_dir
from hdmi_store import migrate_settings

logger = logging.getLogger("Audio Toolbox")


class Plugin:
    def __init__(self):
        self._pulse = Pulse()
        self._runtime = Path(f"/run/user/{os.getuid()}")
        self._lock = self._runtime / "decky-audio-toolbox.lock"
        folder = settings_dir()
        try:
            migrate_settings(folder)
        except OSError:
            logger.exception("Could not import previous audio settings")
        self._apps = AppModes(folder)
        self._eq = Equalizer(folder, self._selected_headphones)
        self._serial = asyncio.Lock()
        self._receiver_lock = asyncio.Lock()
        self._candidate = None
        self._repair = None
        self._result = "idle"

    def _selected_headphones(self):
        output = current_output(self._pulse, self._pulse.items("sinks"))
        return output.serial if output.kind == "headphones" else ""

    def _status(self):
        state = {
            "app": self._apps.view(),
            "eq": self._eq.status(),
            "pairing": pairing(),
            "recovery": self._result,
        }
        try:
            devices = audio_devices(self._pulse)
            state["devices"] = [device.status() for device in devices]
            current = next((device for device in devices if device.selected), None)
            if current and current.hdmi:
                state["output"] = current.hdmi.status()
            elif not devices:
                state["error"] = "no_output"
        except AudioError as error:
            state["error"] = str(error)
        except Exception:
            logger.exception("Could not read audio status")
            state["error"] = "pulse"
        return state

    def _change(self, token, mode, key):
        try:
            if self._apps.key != key:
                raise AudioError("changed")
            with exclusive(self._lock):
                before = discover(self._pulse)
                if token != before.token:
                    raise AudioError("changed")
                output = Switcher(self._pulse).change(token, mode)
                self._apps.selected(before, output, mode)
            return self._status()
        except AudioError as error:
            return {**self._status(), "error": str(error)}
        except Exception:
            logger.exception("Could not switch HDMI audio")
            return {**self._status(), "error": "verify"}

    async def get_status(self):
        async with self._serial:
            return await asyncio.to_thread(self._status)

    def _select_device(self, token):
        try:
            with exclusive(self._lock):
                changed = select_device(self._pulse, token)
                if changed:
                    self._apps.release()
                self._eq.refresh()
                if changed and self._eq.error == "eq_failed":
                    return {**self._status(), "error": "eq_switch_failed"}
            return self._status()
        except AudioError as error:
            return {**self._status(), "error": str(error)}
        except Exception:
            logger.exception("Could not select output")
            return {**self._status(), "error": "verify"}

    async def set_output(self, token: str):
        async with self._serial:
            if self._result == "running":
                return {**await asyncio.to_thread(self._status), "error": "busy"}
            return await asyncio.to_thread(self._select_device, token)

    async def set_mode(self, token: str, mode: str, key: str = ""):
        if not isinstance(token, str) or mode not in ("2.0", "5.1", "7.1", "restore"):
            return {"error": "unsupported"}
        async with self._serial:
            if self._result == "running":
                return {**await asyncio.to_thread(self._status), "error": "busy"}
            return await asyncio.to_thread(self._change, token, mode, key)

    async def get_receiver(self, expected: str = ""):
        mode = expected if expected in ("2.0", "5.1", "7.1") else ""
        # Avoid simultaneous eISCP connections during a refresh and a profile switch.
        async with self._receiver_lock:
            if self._result == "running":
                return {"state": "off"}
            return await asyncio.to_thread(receiver_status, mode)

    def _sync(self, appid, name):
        key, label = identify(appid, name, self._runtime)
        if key == self._apps.key:
            self._candidate = None
            return False
        # Require two observations before leaving a running application.
        # Opening the overlay can momentarily blank Steam's current app.
        if self._apps.key and self._candidate != key:
            self._candidate = key
            return False
        if self._apps.needs_audio(key):
            with exclusive(self._lock):
                self._apps.enter(self._pulse, key, label)
        else:
            self._apps.enter(self._pulse, key, label)
        self._candidate = None
        return True

    async def sync_app(self, appid: str, name: str):
        async with self._serial:
            try:
                if self._result == "running":
                    return False
                changed = await asyncio.to_thread(self._sync, appid, name)
                return await asyncio.to_thread(self._eq.refresh) or changed
            except AudioError:
                # A competing recovery has the file lock. Retry on a later sample.
                return False

    async def edit_preference(self, key: str, action: str):
        async with self._serial:
            try:
                await asyncio.to_thread(self._apps.edit, key, action)
            except AudioError as error:
                return {**await asyncio.to_thread(self._status), "error": str(error)}
            return await asyncio.to_thread(self._status)

    async def search_eq(self, key: str, query: str, page: int, force: bool = False):
        try:
            return await asyncio.to_thread(self._eq.search, key, query, page, force is True)
        except (AudioError, ValueError, OSError) as exc:
            return {
                "items": [],
                "total": 0,
                "error": str(exc) if isinstance(exc, AudioError) else "network",
            }

    async def set_eq(self, device: str, serial: str, profile: str, action: str):
        async with self._serial:
            try:
                await asyncio.to_thread(self._eq.set, device, serial, profile, action)
            except (AudioError, OSError, ValueError) as exc:
                code = str(exc) if isinstance(exc, AudioError) else "eq_failed"
                return {**await asyncio.to_thread(self._status), "eqError": code}
            return await asyncio.to_thread(self._status)

    async def search_receivers(self):
        if self._result == "running":
            return {"items": [], "error": "busy"}
        try:
            async with self._receiver_lock:
                return {"items": await asyncio.to_thread(discover_receivers)}
        except OSError:
            return {"items": [], "error": "search_failed"}

    async def pair_receiver(self, ip: str):
        async with self._serial:
            try:
                if self._result == "running":
                    raise AudioError("busy")
                async with self._receiver_lock:
                    await asyncio.to_thread(pair, ip)
                self._result = "idle"
            except (AudioError, ValueError, OSError) as exc:
                code = str(exc) if isinstance(exc, AudioError) else "pair_failed"
                return {**await asyncio.to_thread(self._status), "pairError": code}
            return await asyncio.to_thread(self._status)

    def _recover(self, token):
        with exclusive(self._lock):
            return recover(self._pulse, token)

    async def _run_repair(self, token):
        try:
            async with self._receiver_lock:
                self._result = await asyncio.to_thread(self._recover, token)
        except AudioError as error:
            self._result = str(error)
        except Exception:
            self._result = "failed"
            logger.warning("AV recovery failed")

    async def start_recovery(self, token: str):
        async with self._serial:
            if self._result != "running" and isinstance(token, str):
                self._result = "running"
                self._repair = asyncio.create_task(self._run_repair(token))
            return await asyncio.to_thread(self._status)

    async def _unload(self):
        if self._repair is not None:
            await asyncio.shield(self._repair)
        async with self._serial:
            await asyncio.to_thread(self._eq.refresh, unload=True)
