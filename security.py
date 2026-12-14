"""Sécurité applicative pure et testable : session, uploads, erreurs, HTML.

Aucune donnée sensible ne doit survivre à une déconnexion ou à une
expiration, aucun secret ne doit apparaître dans un message d'erreur,
et un fichier uploadé est validé sur son contenu, pas seulement son nom.
"""
import html
import re

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_BACKUP_BYTES = 20 * 1024 * 1024
# Seule clé conservée après purge : le compteur anti-force-brute.
SESSION_KEEP_KEYS = frozenset({"attempts"})

_SECRET_PATTERNS = (
    re.compile(r"(?i)(supabase_key|api[_-]?key|password|passwd|secret|token|bearer)\s*[:=]\s*\S+"),
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    re.compile(r"https?://[^\s/@]+:[^\s/@]+@"),
)


def purge_session(state) -> list:
    """Supprime toutes les clés de session sauf le compteur anti-force-brute.

    Retourne les clés supprimées. Fonctionne sur un dict comme sur
    st.session_state (mapping mutable).
    """
    removed = []
    for key in list(state.keys()):
        if key not in SESSION_KEEP_KEYS:
            state.pop(key, None)
            removed.append(key)
    return removed


def escape_html(value) -> str:
    """Échappe une donnée dynamique avant injection dans du HTML."""
    return html.escape("" if value is None else str(value), quote=True)


def redact_secrets(text: str) -> str:
    """Masque toute valeur ressemblant à un secret dans un texte."""
    out = str(text)
    for pattern in _SECRET_PATTERNS:
        out = pattern.sub("[masqué]", out)
    return out


def safe_error_message(context: str, exc: Exception | None = None) -> str:
    """Message d'erreur lisible, sans détail technique ni secret.

    Le détail de l'exception n'est jamais affiché : il peut contenir des
    chemins, des URLs avec identifiants ou des fragments de données.
    """
    return (f"{context} : l'opération a échoué. Vérifiez le fichier ou la "
            "configuration, puis réessayez. Aucune donnée n'a été modifiée.")


def validate_upload(name: str, size: int, head: bytes,
                    allowed=("csv", "xlsx"), max_bytes=MAX_UPLOAD_BYTES) -> str:
    """Valide un upload (taille, extension, signature de contenu).

    Retourne l'extension validée ou lève ValueError avec un motif lisible
    ne contenant ni le nom complet ni le contenu du fichier.
    """
    if size is None or size < 0:
        raise ValueError("Fichier illisible : taille inconnue.")
    if size == 0:
        raise ValueError("Fichier vide.")
    if size > max_bytes:
        raise ValueError(f"Fichier trop volumineux (maximum {max_bytes // (1024 * 1024)} Mo).")
    suffix = str(name or "").rsplit(".", 1)[-1].lower() if "." in str(name or "") else ""
    if suffix not in allowed:
        raise ValueError("Format de fichier non pris en charge.")
    head = bytes(head or b"")
    if suffix == "xlsx" and not head.startswith(b"PK\x03\x04"):
        raise ValueError("Contenu incohérent avec un fichier XLSX.")
    if suffix == "csv" and (b"\x00" in head or head.startswith(b"PK\x03\x04")):
        raise ValueError("Contenu incohérent avec un fichier CSV texte.")
    if suffix == "json" and not head.lstrip().startswith(b"{"):
        raise ValueError("Contenu incohérent avec une sauvegarde JSON.")
    return suffix
