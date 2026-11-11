import json
from uuid import uuid4

import pytest

from app.events.envelope import EnvelopeError, parse_envelope


def make_raw(**overrides):
    data = {
        "event_id": str(uuid4()),
        "event_type": "erp.grn.posted",
        "occurred_at": "2026-11-11T10:00:00+08:00",
        "source": "erp-trade",
        "aggregate_id": "GRN-0001",
        "version": 1,
        "payload": {"lines": []},
    }
    data.update(overrides)
    return json.dumps(data).encode()


def test_parse_valid_envelope():
    env = parse_envelope(make_raw())
    assert env.event_type == "erp.grn.posted"
    assert env.aggregate_id == "GRN-0001"


def test_parse_java_camel_case_envelope():
    raw = json.dumps({
        "eventId": "3f1d1a2e-1111-4c2b-9d3e-1234567890ab",
        "eventType": "erp.po.approved",
        "occurredAt": "2026-11-11T10:00:00.123456+08:00",
        "source": "erp-trade",
        "aggregateId": "PO202511150001",
        "version": 1,
        "payload": {"poId": 1},
    }).encode()
    env = parse_envelope(raw)
    assert str(env.event_id) == "3f1d1a2e-1111-4c2b-9d3e-1234567890ab"
    assert env.event_type == "erp.po.approved"
    assert env.aggregate_id == "PO202511150001"
    assert env.payload == {"poId": 1}


def test_parse_utc_z_suffix():
    env = parse_envelope(make_raw(occurred_at="2026-11-11T02:00:00Z"))
    assert env.occurred_at.hour == 2


def test_reject_bad_json():
    with pytest.raises(EnvelopeError):
        parse_envelope(b"not-json")


def test_reject_missing_event_type():
    raw = make_raw()
    data = json.loads(raw)
    data.pop("event_type")
    with pytest.raises(EnvelopeError):
        parse_envelope(json.dumps(data).encode())


def test_reject_bad_version():
    with pytest.raises(EnvelopeError):
        parse_envelope(make_raw(version=0))
