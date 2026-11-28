from __future__ import annotations

import logging

from alivia_actuator_edge.dispatch.domain.models import Outcome

log = logging.getLogger("alivia.actuator.report")


NAMES = {"DOOR": "PUERTA", "WINDOW": "VENTANA", "CURTAIN": "CORTINA", "LIGHT": "LUZ"}
STATES = {"open": "ABIERTA", "closed": "CERRADA", "on": "ENCENDIDA", "off": "APAGADA"}
AFTER = {"open": "open", "close": "closed", "on": "on", "off": "off"}


class LogReporter:
    """Deja en el log, en una línea legible, cómo quedó cada dispositivo tras una orden (o por qué falló)."""

    def __init__(self, table=None) -> None:
        self._table = table

    async def report(self, outcome: Outcome) -> None:
        device = self._table.get(outcome.device_id) if self._table is not None else None
        name = NAMES.get(device.kind.value, device.kind.value) if device is not None else "DISPOSITIVO"
        label = f"{name} (id {outcome.device_id})"
        if outcome.ok:
            state = STATES.get(outcome.state or AFTER.get(outcome.action, ""), outcome.state or outcome.action)
            log.info("%s quedó %s en %d ms [%s]", label, state, outcome.elapsed_ms, outcome.source or "orden")
        else:
            log.warning("%s FALLÓ al %s: %s", label, outcome.action, outcome.detail or "sin detalle")


class NullReporter:
    async def report(self, outcome: Outcome) -> None:
        return None
