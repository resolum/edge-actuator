import asyncio
import logging

from alivia_actuator_edge.devices.domain.model import StaticDeviceTable
from alivia_actuator_edge.dispatch.domain.models import Outcome
from alivia_actuator_edge.dispatch.infrastructure.reporters import LogReporter
from alivia_actuator_edge.shared.config import DeviceCfg


def test_logs_how_each_device_ended(caplog):
    table = StaticDeviceTable.from_config([DeviceCfg(4, "8E:94:DF:4C:E5:2D", "DOOR"), DeviceCfg(2, "8E:94:DF:4C:E5:30", "LIGHT")])
    reporter = LogReporter(table)
    with caplog.at_level(logging.INFO, logger="alivia.actuator.report"):
        asyncio.run(reporter.report(Outcome("c1", 4, "open", True, elapsed_ms=700, source="voice")))
        asyncio.run(reporter.report(Outcome("c2", 2, "on", False, detail="SERVO_TIMEOUT")))
    assert "PUERTA (id 4) quedó ABIERTA en 700 ms [voice]" in caplog.text
    assert "LUZ (id 2) FALLÓ al on: SERVO_TIMEOUT" in caplog.text
