from alivia_actuator_edge.dispatch.domain.models import Outcome
from alivia_actuator_edge.events.state_reporter import DeviceStateBook


def test_payload_marks_connection_state_failures_and_battery():
    book = DeviceStateBook()
    book.record(Outcome(correlation_id="c1", device_id=4, action="open", ok=True))
    book.record(Outcome(correlation_id="c2", device_id=2, action="on", ok=False, detail="SERVO_TIMEOUT"))
    payload = book.payload([2, 3, 4], online={4, 2}, battery={4: 80}, pending_events=1, uptime_s=12)

    assert payload["edge"] == {"pendingEvents": 1, "uptimeS": 12}
    light, window, door = payload["devices"]
    assert door["connectionStatus"] == "CONNECTED" and door["currentState"] == "open" and door["batteryPct"] == 80
    assert light["operationalStatus"] == "FAILED" and light["faults"] == ["SERVO_TIMEOUT"]
    assert window["connectionStatus"] == "DISCONNECTED" and "currentState" not in window


def test_a_later_success_clears_the_failure():
    book = DeviceStateBook()
    book.record(Outcome(correlation_id="c1", device_id=2, action="on", ok=False))
    book.record(Outcome(correlation_id="c2", device_id=2, action="off", ok=True, state="off"))
    [light] = book.payload([2], online=set(), battery={}, pending_events=0, uptime_s=0)["devices"]
    assert light["operationalStatus"] == "OK" and light["currentState"] == "off"
