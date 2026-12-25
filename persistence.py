"""Versioned persistence contract for the dedicated Daily Dash installation."""
from __future__ import annotations

from backup import DATASETS, restore_datasets

STATE_SCHEMA_VERSION = 1


def build_state_payload(
    datasets: dict,
    rules: dict | None = None,
    decisions: dict | None = None,
    settings: dict | None = None,
    match_decisions: list | None = None,
) -> dict:
    """Build a stable, complete DB payload using the same 13 datasets as local backups."""
    if not isinstance(datasets, dict):
        raise ValueError("datasets doit être un dictionnaire.")
    normalized = {}
    for name in DATASETS:
        records = datasets.get(name) or []
        if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
            raise ValueError(f"Jeu de données invalide : {name}.")
        normalized[name] = [dict(row) for row in records]
    return {
        "schema_version": STATE_SCHEMA_VERSION,
        "datasets": normalized,
        "rules": rules if isinstance(rules, dict) else {},
        "decisions": decisions if isinstance(decisions, dict) else {},
        "match_decisions": [dict(row) for row in (match_decisions or []) if isinstance(row, dict)],
        "settings": settings if isinstance(settings, dict) else {},
    }


def normalize_state_payload(data: dict) -> dict:
    """Validate current payloads and safely wrap the former flat four-dataset format."""
    if not isinstance(data, dict):
        raise ValueError("État persistant invalide : objet JSON attendu.")
    if "schema_version" in data or "datasets" in data:
        if data.get("schema_version") != STATE_SCHEMA_VERSION:
            raise ValueError("Version de l'état persistant non prise en charge.")
        datasets = data.get("datasets")
        if not isinstance(datasets, dict):
            raise ValueError("État persistant invalide : datasets manquant.")
        unknown = set(datasets) - set(DATASETS)
        if unknown:
            raise ValueError("État persistant invalide : catégories inconnues.")
        rules = data.get("rules")
        decisions = data.get("decisions")
        settings = data.get("settings")
        match_decisions = data.get("match_decisions")
    else:
        # Backward compatibility with the legacy flat payload (transactions/factures/
        # salaries/chantiers). Missing categories are represented as empty lists.
        datasets = data
        rules, decisions, settings, match_decisions = {}, {}, {}, []
    if not all(isinstance(datasets.get(name, []), list) for name in DATASETS):
        raise ValueError("État persistant invalide : une catégorie n'est pas une liste.")
    for name in DATASETS:
        if not all(isinstance(row, dict) for row in datasets.get(name, [])):
            raise ValueError(f"État persistant invalide : lignes incorrectes dans {name}.")
    if rules is not None and not isinstance(rules, dict):
        raise ValueError("État persistant invalide : rules.")
    if decisions is not None and not isinstance(decisions, dict):
        raise ValueError("État persistant invalide : decisions.")
    if settings is not None and not isinstance(settings, dict):
        raise ValueError("État persistant invalide : settings.")
    if match_decisions is not None and not isinstance(match_decisions, list):
        raise ValueError("État persistant invalide : match_decisions.")
    return build_state_payload(
        datasets,
        rules=rules,
        decisions=decisions,
        settings=settings,
        match_decisions=match_decisions,
    )


def restore_state_payload(data: dict) -> tuple[dict, dict]:
    """Return normalized metadata and reconstructed DataFrames; caller owns session state."""
    payload = normalize_state_payload(data)
    return payload, restore_datasets(payload)
