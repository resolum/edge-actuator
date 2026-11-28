"""Estado de los dispositivos y latido del edge hacia el backend (PUT /api/v1/edge/device-states)."""
from __future__ import annotations

import asyncio
import json
import logging
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Callable, Iterable

from alivia_actuator_edge.dispatch.domain.models import Outcome

log = logging.getLogger("alivia.actuator.states")

STATES_PATH = "/api/v1/edge/device-states"
# Estado que deja cada acción cuando el embebido no informa uno propio.
STATE_AFTER_ACTION = {"open": "open", "close": "closed", "on": "on", "off": "off"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class DeviceStateBook:
    """Lo último que el edge sabe de cada dispositivo: su estado, si falló y cuándo se le escuchó."""

    def __init__(self) -> None:
        self.state: dict[int, str] = {}
        self.failed: dict[int, str] = {}
        self.heard_at: dict[int, str] = {}

    def record(self, outcome: Outcome) -> None:
        if outcome.ok:
            self.failed.pop(outcome.device_id, None)
            state = outcome.state or STATE_AFTER_ACTION.get(outcome.action, "")
            if state:
                self.state[outcome.device_id] = state
        else:
            self.failed[outcome.device_id] = outcome.detail or "COMMAND_FAILED"
        self.heard_at[outcome.device_id] = _now()

    def payload(self, device_ids: Iterable[int], online: set[int], battery: dict[int, int],
                pending_events: int, uptime_s: int) -> dict:
        now = _now()
        devices = []
        for device_id in device_ids:
            connected = device_id in online
            if connected:
                self.heard_at[device_id] = now
            item = {
                "deviceId": device_id,
                "connectionStatus": "CONNECTED" if connected else "DISCONNECTED",
                "operationalStatus": "FAILED" if device_id in self.failed else "OK",
                "observedAt": now,
            }
            if device_id in self.state:
                item["currentState"] = self.state[device_id]
            if device_id in self.heard_at:
                item["lastCommunicationAt"] = self.heard_at[device_id]
            if device_id in battery:
                item["batteryPct"] = battery[device_id]
            if device_id in self.failed:
                item["faults"] = [self.failed[device_id]]
            devices.append(item)
        return {"reportedAt": now, "edge": {"pendingEvents": pending_events, "uptimeS": uptime_s}, "devices": devices}


class DeviceStateReporter:
    """Envía el estado de todos los dispositivos al cambiar algo (orden, conexión de un ESP32) y como latido periódico.

    Se usa como reportero de resultados (`report`) y como oyente de conexiones del hub (`changed`). Nunca bloquea a quien
    avisa: el envío corre en su propia tarea y, si el backend no responde, se reintenta en el siguiente latido.
    """

    def __init__(self, device_ids: Callable[[], Iterable[int]], online_ids: Callable[[], set[int]],
                 battery: Callable[[], dict[int, int]], base_url: str, credential: str, *,
                 interval_s: float = 30.0, timeout_s: float = 10.0, pending_events: Callable[[], int] = lambda: 0) -> None:
        if not credential:
            raise ValueError("falta la credencial del edge (formato <edgeId>.<secreto>)")
        self._device_ids, self._online_ids, self._battery = device_ids, online_ids, battery
        self._pending_events = pending_events
        self._url = base_url.rstrip("/") + STATES_PATH
        self._credential, self._interval, self._timeout = credential, interval_s, timeout_s
        self._book = DeviceStateBook()
        self._wake = asyncio.Event()
        self._started = time.monotonic()
        self._task: asyncio.Task | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self.sent = 0

    async def report(self, outcome: Outcome) -> None:
        self._book.record(outcome)
        self._wake.set()

    def changed(self) -> None:
        """Un ESP32 se conectó o se desconectó; puede llamarse desde otro hilo."""
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._wake.set)

    def start(self) -> None:
        if self._task is None:
            self._loop = asyncio.get_running_loop()
            self._task = self._loop.create_task(self._run(), name="edge-device-states")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _run(self) -> None:
        while True:
            payload = self._book.payload(sorted(self._device_ids()), self._online_ids(), self._battery(),
                                         self._pending_events(), int(time.monotonic() - self._started))
            try:
                await asyncio.to_thread(self._put, payload)
                self.sent += 1
            except Exception as exc:  # noqa: BLE001 - sin red se reintenta en el siguiente latido
                log.warning("no se pudo informar el estado de los dispositivos: %s", exc)
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=self._interval)
            except asyncio.TimeoutError:
                pass

    def _put(self, payload: dict) -> None:
        request = urllib.request.Request(
            self._url, data=json.dumps(payload).encode(), method="PUT",
            headers={"Authorization": f"Bearer {self._credential}", "Content-Type": "application/json",
                     "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                body = json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"HTTP {exc.code}: {exc.read()[:300].decode(errors='replace')}") from None
        rejected = [r for r in body.get("results", []) if r.get("status") == "REJECTED"]
        if rejected:
            log.warning("el backend rechazó el estado de %s", rejected)
