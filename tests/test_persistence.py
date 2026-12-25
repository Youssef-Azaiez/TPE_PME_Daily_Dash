import pytest

from backup import DATASETS
from persistence import (
    STATE_SCHEMA_VERSION,
    build_state_payload,
    normalize_state_payload,
    restore_state_payload,
)


def test_build_state_payload_covers_all_thirteen_datasets():
    payload = build_state_payload({"transactions": [{"amount": 12.5}]})
    assert payload["schema_version"] == STATE_SCHEMA_VERSION
    assert tuple(payload["datasets"]) == DATASETS
    assert payload["datasets"]["transactions"] == [{"amount": 12.5}]
    assert all(payload["datasets"][name] == [] for name in DATASETS if name != "transactions")


def test_round_trip_restores_all_dataset_keys_and_rows():
    source = {name: [{"record_id": name, "amount": 12}] for name in DATASETS}
    payload = build_state_payload(
        source,
        rules={"mapping": {"virement": "transfer"}},
        decisions={"ignored": ["x"]},
        settings={"opening_balance": 1500},
        match_decisions=[{"invoice_id": "F-1"}],
    )
    normalized, frames = restore_state_payload(payload)
    assert set(frames) == set(DATASETS)
    assert all(frames[name] is not None for name in DATASETS)
    assert normalized["rules"]["mapping"]["virement"] == "transfer"
    assert normalized["settings"]["opening_balance"] == 1500
    assert normalized["match_decisions"] == [{"invoice_id": "F-1"}]


def test_legacy_flat_payload_is_upgraded_without_losing_rows():
    normalized = normalize_state_payload({
        "transactions": [{"amount": 20}],
        "factures": [{"invoice_id": "F-2"}],
    })
    assert normalized["schema_version"] == STATE_SCHEMA_VERSION
    assert normalized["datasets"]["transactions"] == [{"amount": 20}]
    assert normalized["datasets"]["factures"] == [{"invoice_id": "F-2"}]
    assert normalized["datasets"]["validations"] == []


@pytest.mark.parametrize("payload", [
    None,
    [],
    {"schema_version": 99, "datasets": {}},
    {"schema_version": 1, "datasets": []},
    {"schema_version": 1, "datasets": {"transactions": "not-a-list"}},
    {"schema_version": 1, "datasets": {"transactions": ["not-an-object"]}},
    {"schema_version": 1, "datasets": {"unknown": []}},
    {"schema_version": 1, "datasets": {}, "settings": []},
])
def test_corrupt_or_incompatible_payload_is_rejected(payload):
    with pytest.raises(ValueError):
        normalize_state_payload(payload)


def test_restore_is_idempotent_for_the_same_payload():
    payload = build_state_payload({"transactions": [{"amount": 4}]})
    first_payload, first_frames = restore_state_payload(payload)
    second_payload, second_frames = restore_state_payload(payload)
    assert first_payload == second_payload
    assert first_frames["transactions"].equals(second_frames["transactions"])
