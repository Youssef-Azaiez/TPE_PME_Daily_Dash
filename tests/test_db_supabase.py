# Tests synthétiques sauvegarde Supabase (aucun réseau réel).
import io
import json
import math
import urllib.error
from unittest.mock import patch

import db


class _Resp:
    # Réponse HTTP minimale pour urlopen mocké.
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return b""


def test_save_state_sanitizes_non_finite_and_surrogates():
    # NaN/Inf/surrogate doivent devenir None/texte propre, JSON strict.
    captured = {}

    def fake_urlopen(req, timeout=5):
        captured["body"] = req.data.decode("utf-8")
        return _Resp()

    data = {"a": float("nan"), "b": float("inf"), "c": [float("-inf")],
            "d": "texte\ud800isolé", "e": 12.5}
    with patch.object(db.urllib.request, "urlopen", fake_urlopen):
        assert db.save_state(("https://x.supabase.co", "k"), "k1", data) is True
    parsed = json.loads(captured["body"])  # parseur strict: NaN rejeté si présent
    assert parsed["data"] == {"a": None, "b": None, "c": [None],
                               "d": "texteisolé", "e": 12.5}


def test_save_state_returns_postgrest_error_body():
    # Le corps d'erreur PostgREST doit être remonté, sans secret.
    body = json.dumps({"code": "22P02", "message": "invalid input"}).encode()
    err = urllib.error.HTTPError("https://x", 400, "Bad Request", {}, io.BytesIO(body))
    with patch.object(db.urllib.request, "urlopen", side_effect=err):
        result = db.save_state(("https://x.supabase.co", "secret-key"), "k1", {})
    assert "400" in result and "22P02" in result and "invalid input" in result
    assert "secret-key" not in result


def test_save_state_without_config_no_network():
    # Sans config: False, aucun appel.
    with patch.object(db.urllib.request, "urlopen") as mock:
        assert db.save_state(None, "k1", {}) is False
        mock.assert_not_called()


def test_frame_to_records_non_finite():
    # inf/-inf/nan DataFrame -> None, finis préservés.
    from backup import frame_to_records
    class F:
        def to_dict(self, _):
            return [{"a": float("inf"), "b": float("-inf"), "c": float("nan"), "d": 2.5}]
    assert frame_to_records(F()) == [{"a": None, "b": None, "c": None, "d": 2.5}]


def test_sanitize_keys_and_null_char():
    # Clés surrogate et \x00 nettoyés (jsonb les rejette).
    captured = {}
    def fake_urlopen(req, timeout=5):
        captured["body"] = req.data.decode("utf-8")
        return _Resp()
    with patch.object(db.urllib.request, "urlopen", fake_urlopen):
        assert db.save_state(("https://x.supabase.co", "k"), "k1",
                             {"cle\ud800": "a\x00b"}) is True
    assert json.loads(captured["body"])["data"] == {"cle": "ab"}
