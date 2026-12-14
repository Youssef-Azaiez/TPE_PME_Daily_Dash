"""Sécurité applicative pure et testable : session, uploads, erreurs, HTML.

Aucune donnée sensible ne doit survivre à une déconnexion ou à une
expiration, aucun secret ne doit apparaître dans un message d'erreur,
et un fichier uploadé est validé sur son contenu, pas seulement son nom.
"""
import html
import io
import re
import zipfile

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


# --- Lot 2 : exports et archives importées ---

MAX_TABLE_ROWS = 200_000
MAX_TABLE_COLUMNS = 200
MAX_XLSX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_XLSX_ENTRIES = 200
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "|", "%")


def neutralize_formula(value):
    """Neutralise l'injection de formule CSV/XLSX à l'export.

    Une cellule texte commençant par =, +, -, @ (ou tab/CR) serait
    interprétée comme formule par Excel/LibreOffice ; le préfixe
    apostrophe force le texte sans altérer les nombres réels.
    """
    if isinstance(value, str) and value.lstrip(" \t\r\n")[:1] in _FORMULA_PREFIXES:
        return "'" + value
    return value


def safe_export_frame(frame):
    """Copie d'un tableau prête à exporter : formules neutralisées."""
    out = frame.copy()
    out.columns = [neutralize_formula(str(c)) for c in out.columns]
    for col in out.columns:
        if out[col].dtype == object:
            out[col] = out[col].map(neutralize_formula)
    return out


def validate_table_shape(rows: int, columns: int) -> None:
    if rows > MAX_TABLE_ROWS or columns > MAX_TABLE_COLUMNS:
        raise ValueError(
            f"Tableau trop grand (maximum {MAX_TABLE_ROWS} lignes, "
            f"{MAX_TABLE_COLUMNS} colonnes).")


def validate_xlsx_archive(data: bytes) -> None:
    """Contrôle l'archive XLSX : structure, macros, taille décompressée.

    Refuse les classeurs à macros (vbaProject), les liens externes et
    les archives disproportionnées (zip bomb), avant tout parsing.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(bytes(data)))
        infos = archive.infolist()
    except Exception:
        raise ValueError("Contenu incohérent avec un fichier XLSX.") from None
    names = {info.filename for info in infos}
    if "xl/workbook.xml" not in names:
        raise ValueError("Contenu incohérent avec un fichier XLSX.")
    if any("vbaproject" in name.lower() for name in names):
        raise ValueError("Classeur avec macros refusé.")
    if any(name.startswith("xl/externalLinks/") for name in names):
        raise ValueError("Classeur avec liens externes refusé.")
    if len(infos) > MAX_XLSX_ENTRIES:
        raise ValueError("Archive XLSX trop complexe.")
    total = sum(info.file_size for info in infos)
    if total > MAX_XLSX_UNCOMPRESSED_BYTES:
        raise ValueError("Archive XLSX trop volumineuse une fois décompressée.")
    if data and total > 100 * len(data) and total > 1024 * 1024:
        raise ValueError("Archive XLSX au taux de compression anormal.")
