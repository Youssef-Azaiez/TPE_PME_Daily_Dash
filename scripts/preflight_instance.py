"""CLI wrapper for the dedicated-instance production preflight."""
import os
import sys

from instance_preflight import validate_instance_config

try:
    import streamlit as st
    secrets = dict(st.secrets)
except Exception:
    secrets = {}

result = validate_instance_config(dict(os.environ), secrets)
for check in result.checks:
    print(f"[OK] {check}")
for error in result.errors:
    print(f"[BLOCK] {error}", file=sys.stderr)
if not result.ok:
    raise SystemExit(1)
print(f"Preflight valide pour l'installation {result.instance_id}. Aucune écriture effectuée.")
