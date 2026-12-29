"""TPE PME Daily Dash : pilotage trésorerie et gestion pour PME.

Importez un export bancaire Excel ou CSV, ou lancez la démonstration
avec des données entièrement fictives.
"""
import hashlib
import html
import io
import os
import time
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from auth import (attempt_state, audit_for_user, authenticate, can, demo_enabled,
                  is_locked, load_users, log_action, record_attempt, require,
                  session_expired, validate_session)
from demo_pilotage import (DEMO_ACHATS, DEMO_CAUTIONS, DEMO_CHANTIER_DOCS, DEMO_ECHEANCES,
                           DEMO_SALARIE_DOCS, DEMO_SOUS_TRAITANTS, DEMO_VALIDATIONS)
from core_operations import normalize_directory, directory_summary, chantier_cost_control
from btp import (achats_analysis, btp_quality_report, chantier_fiche, coherence_report,
                 documents_analysis, normalize_btp,
                 sous_traitants_analysis, supplier_due, supplier_schedule)
from backup import (build_backup, frame_to_records, is_encrypted_backup,
                    read_backup, restore_datasets)
from dashboard import executive_dashboard, filter_notice, notifications
from formatting import fmt_eur, format_frame, widget_key
# Alignement feuilles/colonnes (proposition auto + validation utilisateur).
from import_mapping import (ZONES as IMPORT_ZONES, apply_mapping, diagnostic_message,
                            mapping_diagnostic, propose_column_mapping,
                            propose_workbook_mapping, read_sheets,
                            template_csv_bytes, template_workbook_bytes)
# Back-end Admin : utilisateurs, paramètres, santé, licence honnête.
from admin import (DEFAULT_SETTINGS, LICENCE_PLACEHOLDER, ROLE_LABELS, create_user,
                   export_admin_config, import_admin_config, public_users,
                   reset_user_password, set_user_disabled, set_user_role,
                   system_health, validate_settings)
# Module facturation électronique (données fictives, aucune transmission).
from facturation_electronique import (DEMO_FACTURES_ELECTRONIQUES, ECHEANCE_PME,
                                      STATUTS, jours_avant_echeance, resume_par_statut)
from security import (MAX_BACKUP_BYTES, purge_session, safe_error_message,
                      safe_export_frame, validate_table_shape, validate_upload,
                      validate_xlsx_archive)
from db import fetch_audit, insert_audit, load_state, save_state, supabase_config
from core import (anomalies, by_category, forecast_with_schedule, kpis, load_rules,
                  CHANTIER_DOCS, SALARIE_DOCS, SOUS_TRAITANT_DOCS, admin_deadlines, all_reminders,
                  caution_alerts, validation_queue,
                  chantier_analysis, collection_plan, detect_columns, document_completeness,
                  executive_summary, health_indicators, invoice_key, make_decision, match_invoices,
                  decisions_from_json, decisions_to_json,
                  merge_accounts, monthly_cashflow,
                  overdue_summary, payroll_summary, period_delta, preprocess, preprocess_employees,
                  contract_alerts, data_freshness, office_expenses, preprocess_chantiers, purchase_summary, validate_employees,
                  weekly_forecast_with_payroll,
                  preprocess_invoices, recurring_charges, top_counterparties,
                  consolidated_transactions, find_duplicates, find_internal_transfers,
                  forecast_breakdown, forecast_quality_report, forecast_scenarios)

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"

# --- Configuration de la page et identité visuelle (logo, thème, styles) ---
st.set_page_config(page_title="Dashboard Trésorerie PME", layout="wide", initial_sidebar_state="expanded")
st.markdown("""<div style="display:flex;align-items:center;gap:16px;margin:4px 0 2px 0">
<svg width="58" height="58" viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Logo TPE PME Daily Dash">
<defs><linearGradient id="lg" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="#7C5CFF"/><stop offset="1" stop-color="#00D4A6"/></linearGradient></defs>
<rect x="2" y="2" width="60" height="60" rx="18" fill="url(#lg)"/>
<path d="M14 42 L26 30 L34 36 L50 18" fill="none" stroke="#0B0B12" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>
<circle cx="50" cy="18" r="4.5" fill="#0B0B12"/>
<path d="M14 50 H50" stroke="#0B0B12" stroke-width="4" stroke-linecap="round" opacity=".55"/>
</svg>
<div><div style="font-size:1.9rem;font-weight:900;letter-spacing:-.02em;line-height:1.05">TPE PME <span style="background:linear-gradient(90deg,#7C5CFF,#00D4A6);-webkit-background-clip:text;background-clip:text;color:transparent">Daily Dash</span></div>
<div style="color:#A7A9C2;font-weight:600">Trésorerie · Chantiers · Équipes · Échéances</div></div></div>""", unsafe_allow_html=True)
st.markdown("""<style>
/* Design Daily Dash 2026 : sombre type Revolut/Sweatcoin, cartes
   arrondies dégradées, navigation pilule, gros chiffres jamais tronqués. */
:root { --card-radius: 22px; --dd-violet:#7C5CFF; --dd-mint:#00D4A6; }
.stApp { background: radial-gradient(1200px 600px at 80% -10%, rgba(124,92,255,.22), transparent 60%),
  radial-gradient(900px 500px at -10% 10%, rgba(0,212,166,.14), transparent 55%), #0B0B12; }
[data-testid="stMetric"] {
  background: linear-gradient(135deg, #1E1E33 0%, #23233F 55%, #2E2456 100%);
  border: 1px solid rgba(255,255,255,.10); border-radius: var(--card-radius);
  padding: 18px 20px; box-shadow: 0 12px 32px rgba(0,0,0,.38); min-width: 0;
}
[data-testid="stMetricLabel"] p { color:#C9CBE0; font-weight:700; letter-spacing:.02em;
  white-space:normal; overflow:visible; }
[data-testid="stMetricValue"] { font-variant-numeric: tabular-nums;
  font-size: clamp(1.15rem, 2.4vw, 1.9rem); font-weight: 850; color:#FFFFFF;
  white-space: normal; overflow: visible; overflow-wrap: anywhere; line-height:1.15; }
[data-testid="stDataFrame"] { font-variant-numeric: tabular-nums; border-radius:18px;
  overflow:hidden; border:1px solid rgba(255,255,255,.10); }
/* Navigation principale en pilules, état actif dégradé bien visible. */
[data-testid="stSegmentedControl"] { background:rgba(255,255,255,.05); border:1px solid rgba(255,255,255,.10);
  border-radius:999px; padding:6px; overflow-x:auto; }
[data-testid="stSegmentedControl"] button { border-radius:999px !important; font-weight:750;
  white-space:nowrap; color:#E8E9F5; }
[data-testid="stSegmentedControl"] button[aria-checked="true"],
[data-testid="stSegmentedControl"] button[data-selected="true"] {
  background:linear-gradient(90deg,var(--dd-violet),var(--dd-mint)) !important; color:#0B0B12 !important; }
[data-testid="stTabs"] [role="tab"] { border-radius:999px; padding:7px 15px; font-weight:750; }
[data-testid="stTabs"] [aria-selected="true"] { background:linear-gradient(90deg,var(--dd-violet),var(--dd-mint)); color:#0B0B12 !important; }
.stButton button, .stDownloadButton button { border-radius:999px; font-weight:800; border:none;
  background:linear-gradient(90deg,var(--dd-violet),var(--dd-mint)); color:#0B0B12; }
.stButton button:disabled { background:rgba(255,255,255,.14); color:#9A9CB5; }
[data-testid="stSidebar"] { background:linear-gradient(180deg,#14142A,#0B0B12); }
h1 { font-weight:900; letter-spacing:-.02em; }
@media (max-width: 700px) { [data-testid="stMetric"] { padding:14px; }
  [data-testid="stSegmentedControl"] { border-radius:22px; } }
@media (prefers-reduced-motion: reduce) { * { transition:none !important; animation:none !important; } }
</style>""", unsafe_allow_html=True)


def demo_banner():
    """Étiquette explicite : ces modules affichent des données fictives."""
    st.caption("🧪 Données de démonstration fictives — importez vos fichiers pour vos données réelles.")


st.caption("Mode personnel de test : privilégiez les données fictives. Les fichiers sont transmis au serveur qui exécute l'application pour être traités en mémoire ; ne considérez pas cet hébergement de démonstration comme adapté aux données bancaires ou RH sensibles.")

def show(frame):
    """Affiche un tableau formaté (logique pure dans formatting.py)."""
    st.dataframe(format_frame(frame), width="stretch", hide_index=True)


# --- Journalisation des actions : session et base permanente si configurée ---
def audit(action, detail=""):
    if st.session_state.get("username"):
        entries = log_action(st.session_state.setdefault("audit", []),
                   st.session_state["username"], st.session_state.get("role", ""), action, detail)
        try:
            insert_audit(supabase_config(dict(st.secrets)), entries[-1])
        except Exception:  # base facultative : le journal de session reste la référence
            entries[-1]["detail"] = (entries[-1].get("detail", "") + " (base injoignable)").strip()


rules = load_rules()


@st.cache_data(show_spinner=False)
def _demo_datasets():
    """Jeux de démonstration lus une seule fois par processus (lot H)."""
    return (preprocess(pd.read_csv(DATA_DIR / "demo_transactions.csv"), rules),
            preprocess_invoices(pd.read_csv(DATA_DIR / "demo_invoices.csv")),
            preprocess_employees(pd.read_csv(DATA_DIR / "demo_employees.csv", dtype=str)),
            preprocess_chantiers(pd.read_csv(DATA_DIR / "demo_chantiers.csv")),
            pd.read_csv(DATA_DIR / "demo_clients.csv"),
            pd.read_csv(DATA_DIR / "demo_suppliers.csv"),
            pd.read_csv(DATA_DIR / "demo_chantier_costs.csv"))

# --- Connexion sécurisée et droits d'accès ---
try:
    configured_secrets = dict(st.secrets)
except Exception:  # secrets absents en environnement local
    configured_secrets = {}
# Démonstration JAMAIS par défaut : APP_ENV=demo ou ALLOW_DEMO_USERS=true
# explicites (variable ou secrets), données fictives uniquement. Sans
# [users] ni activation démo, le démarrage est refusé (fail-closed).
APP_ENV = str(os.getenv("APP_ENV") or configured_secrets.get("APP_ENV") or "").strip().lower()
DEMO_MODE = demo_enabled(configured_secrets, APP_ENV)
try:
    users = load_users(configured_secrets, environment=APP_ENV)
    # Comptes créés/modifiés dans l'Admin (session) : ils priment sur la
    # configuration de démarrage, sans jamais écrire de secret en clair.
    if st.session_state.get("admin_users"):
        users = {**users, **st.session_state["admin_users"]}
except (RuntimeError, ValueError) as exc:
    st.error(f"Configuration d'authentification invalide : {exc}")
    st.stop()
with st.sidebar:
    st.header("🔐 Connexion")
    if st.session_state.get("role"):
        st.success(f"Connecté : {st.session_state['username']} ({st.session_state['role']})")
        if st.button("Se déconnecter"):
            audit("Déconnexion")
            purge_session(st.session_state)
            st.rerun()
    else:
        username = st.text_input("Identifiant")
        password = st.text_input("Mot de passe", type="password")
        if st.button("Se connecter", width="stretch"):
            _attempts = attempt_state(username, time.time())
            if is_locked(_attempts, time.time()):
                st.error("Trop de tentatives : connexion verrouillée 5 minutes.")
            else:
                role = authenticate(users, username, password)
                record_attempt(username, bool(role), time.time())
                entries = log_action(st.session_state.setdefault("audit", []),
                           username.strip().lower(), role or "-",
                           "Connexion réussie" if role else "Échec de connexion")
                try:
                    insert_audit(supabase_config(configured_secrets), entries[-1])
                except Exception:  # base facultative, connexion locale inchangée
                    entries[-1]["detail"] = "base injoignable"
                if role:
                    st.session_state["role"] = role
                    st.session_state["username"] = username.strip().lower()
                    st.session_state["last_activity"] = time.time()
                    st.session_state["login_at"] = time.time()
                    st.rerun()
                else:
                    st.error("Identifiants incorrects.")
        if DEMO_MODE and not configured_secrets.get("users"):
            st.warning("⚠️ Mode démonstration explicitement activé : comptes publics "
                       "admin / admin-demo, user / user-demo, viewer / viewer-demo. "
                       "Données fictives uniquement, ne jamais importer de données réelles.")
role = st.session_state.get("role")
if role and not validate_session(users, st.session_state.get("username"), role):
    purge_session(st.session_state)
    role = None
    st.warning("Session invalidée : compte ou rôle modifié, reconnectez-vous.")
elif role and session_expired(st.session_state.get("last_activity", 0), time.time(),
                              st.session_state.get("login_at")):
    purge_session(st.session_state)
    role = None
    st.warning("Session expirée après 30 minutes d'inactivité, reconnectez-vous.")
elif role:
    st.session_state["last_activity"] = time.time()
if not role:
    st.info("🔐 Connectez-vous depuis le panneau latéral pour accéder au tableau de bord.")
    st.stop()
if not can(role, "export"):
    # Le bouton de téléchargement intégré aux tableaux contournerait la
    # permission export : barre d'outils des tableaux masquée hors admin.
    st.markdown("<style>[data-testid='stElementToolbar']{display:none!important}</style>",
                unsafe_allow_html=True)
_display_name = {"admin": "Admin", "user": "Utilisateur", "viewer": "Lecteur"}.get(
    st.session_state.get("username", ""), st.session_state.get("username", "").title())
st.markdown(f"### 👋 Bienvenue, {html.escape(_display_name)} <span style='color:#A7A9C2;font-size:.95rem'>· rôle {role}</span>",
            unsafe_allow_html=True)

# Paramètres restaurés (solde d'ouverture, prévisions) : appliqués avant
# la création des widgets, Streamlit interdisant de modifier l'état
# d'un widget déjà instancié dans le même passage.
_pending_settings = st.session_state.pop("pending_settings", None)
if _pending_settings:
    st.session_state["opening_balance_value"] = float(_pending_settings.get("opening_balance") or 0.0)
    _fc = _pending_settings.get("forecast") or {}
    st.session_state["forecast_delay_days"] = int(_fc.get("client_delay_days") or 0)
    st.session_state["forecast_revenue_change"] = int(_fc.get("revenue_change_pct") or 0)
with st.sidebar:
    st.header("📂 Données")
    read_only = not can(role, "import")
    if read_only:
        st.caption("Rôle lecture seule : les imports sont réservés aux rôles admin et user, la démonstration reste consultable.")
    # Bouton Admin : ramène au back-end / paramètres (admin uniquement).
    if can(role, "admin"):
        if st.button("⚙️ Admin / Paramètres", width="stretch"):
            st.session_state["nav_group"] = "⚙️ Admin"
            st.rerun()
    # Classeur unique multi-feuilles : alignement proposé, puis vérifié
    # et corrigé par l'utilisateur avant tout import (étape obligatoire).
    workbook_file = None if read_only else st.file_uploader(
        "📗 Classeur unique multi-feuilles (transactions, factures, chantiers…)",
        type=["xlsx", "csv"], max_upload_size=10, key="workbook_upload",
        help="Les feuilles et colonnes sont alignées automatiquement, "
             "puis vous vérifiez et corrigez avant l'import.")
    # Modèles téléchargeables par zone, en-têtes attendus + exemple.
    with st.expander("⬇️ Modèles d'import (alignement)"):
        # Modèles réservés aux rôles qui importent (viewer : aucun export).
        if read_only:
            st.caption("Modèles réservés aux rôles admin et user.")
        else:
            st.download_button("Classeur modèle complet (toutes les zones)",
                               template_workbook_bytes(), "daily-dash-modeles.xlsx",
                               "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                               key="tpl_all")
            for _zone, _spec in IMPORT_ZONES.items():
                st.download_button(f"Modèle {_spec['label']} (CSV)",
                                   template_csv_bytes(_zone), f"modele-{_zone}.csv",
                                   "text/csv", key=f"tpl_{_zone}")
    uploaded = None if read_only else st.file_uploader("Export(s) bancaire(s) (.xlsx, .csv)", type=["xlsx", "csv"], accept_multiple_files=True, max_upload_size=10)
    invoices_file = None if read_only else st.file_uploader("Factures clients (optionnel, XLSX/CSV)",
                                     type=["xlsx", "csv"], max_upload_size=10)
    employees_file = None
    if can(role, "salaries"):
        employees_file = st.file_uploader("Fiches salariés fictives ou de test (admin uniquement)",
                                          type=["xlsx", "csv"], max_upload_size=10)
    clients_file = None if read_only else st.file_uploader("Répertoire clients (optionnel, CSV/XLSX)", type=["xlsx", "csv"], max_upload_size=10)
    suppliers_file = None if read_only else st.file_uploader("Répertoire fournisseurs (optionnel, CSV/XLSX)", type=["xlsx", "csv"], max_upload_size=10)
    chantiers_file = None
    if can(role, "prevision") and not read_only:
        chantiers_file = st.file_uploader("Chantiers (CSV/XLSX)", type=["xlsx", "csv"], max_upload_size=10)
    chantier_costs_file = None
    if can(role, "prevision") and not read_only:
        chantier_costs_file = st.file_uploader("Coûts détaillés par chantier (CSV/XLSX)", type=["xlsx", "csv"], max_upload_size=10)
    btp_files = {}
    if can(role, "prevision") and not read_only:
        with st.expander("🏗️ Modules BTP (imports CSV/XLSX)"):
            for _mod, _label in (("achats", "Achats / bons de commande"), ("cautions", "Cautions et retenues"),
                                 ("documents", "Documents (salariés, fournisseurs, sous-traitants, chantiers)"),
                                 ("sous_traitants", "Sous-traitants"), ("echeances", "Échéances administratives"),
                                 ("validations", "Validations internes")):
                btp_files[_mod] = st.file_uploader(_label, type=["xlsx", "csv"],
                                                   max_upload_size=10, key=f"btp_{_mod}")
            st.caption("Sans import, ces modules affichent « non renseigné » hors démonstration. "
                       "Les lignes invalides sont rejetées avec leur raison.")
    demo = st.button("▶️ Lancer la démonstration (données fictives)", width="stretch")
    opening_balance = st.number_input(
        "Solde d'ouverture (€)",
        key="opening_balance_value",
        disabled=not can(role, "settings"),
        help="Solde bancaire total juste avant la première opération importée. Pour plusieurs comptes, saisissez la somme de leurs soldes d'ouverture.",
    )
    st.caption("Les prévisions utilisent ce solde d'ouverture + les mouvements importés. Ne saisissez pas le solde actuel si les mouvements importés le couvrent déjà.")
    st.markdown(
        "**Colonnes attendues** : contrepartie, montant, date. "
        "Formats acceptés : CSV et XLSX. Les anciens fichiers XLS doivent être convertis."
    )

# --- Lecture sécurisée des fichiers importés (taille et format contrôlés) ---
def read_table(file, *permissions):
    """Lit un fichier contrôlé, droits vérifiés au moment de l'exécution.

    Taille, extension, signature, archive XLSX (macros/liens externes/
    zip bomb refusés) et dimensions du tableau sont contrôlés avant et
    après parsing ; un bouton masqué ne suffit jamais.
    """
    require(role, "import")
    for permission in permissions:
        require(role, permission)
    try:
        data = file.getvalue()
    except Exception:
        pos = file.tell()
        data = file.read()
        file.seek(pos)
    suffix = validate_upload(file.name, len(data), data[:512])
    if suffix == "csv":
        frame = pd.read_csv(io.BytesIO(data), sep=None, engine="python",
                            on_bad_lines="error")
    else:
        validate_xlsx_archive(data)
        frame = pd.read_excel(io.BytesIO(data), engine="openpyxl")
    validate_table_shape(len(frame), len(frame.columns))
    return frame


def export_csv_download(label, frame, filename, key):
    """Export CSV réservé à la permission export, formules neutralisées."""
    require(role, "export")
    st.download_button(label, safe_export_frame(frame).to_csv(index=False).encode("utf-8-sig"),
                       filename, "text/csv", key=key)



# --- Alignement import : proposition automatique, vérification obligatoire ---
# Aucun import des zones principales sans validation explicite du mapping
# par l'utilisateur : il vérifie feuille par feuille, corrige colonne par
# colonne, voit l'aperçu et le diagnostic, puis valide. Annulation possible.
def _file_signature(files) -> str:
    """Empreinte des fichiers en attente : tout changement revalide."""
    digest = hashlib.sha256()
    for file in files:
        digest.update(str(file.name).encode())
        digest.update(file.getvalue())
    return digest.hexdigest()


def _pending_import_sources():
    """Sources en attente d'alignement : classeur unique + fichiers par zone."""
    sources, files = [], []
    if workbook_file is not None:
        files.append(workbook_file)
        sources.append({"id": "classeur", "label": f"Classeur {workbook_file.name}",
                        "file": workbook_file, "zone_hint": None})
    singles = ((uploaded or [], "transactions"), ([invoices_file] if invoices_file else [], "factures_clients"),
               ([employees_file] if employees_file else [], "salaries"),
               ([clients_file] if clients_file else [], "clients"),
               ([suppliers_file] if suppliers_file else [], "fournisseurs"),
               ([chantiers_file] if chantiers_file else [], "chantiers"))
    for group, zone in singles:
        for index, file in enumerate(group):
            files.append(file)
            sources.append({"id": f"{zone}-{index}-{file.name}",
                            "label": f"{IMPORT_ZONES[zone]['label']} — {file.name}",
                            "file": file, "zone_hint": zone})
    return sources, files


def _read_source_sheets(source):
    """Lit les feuilles d'une source après contrôles de sécurité habituels."""
    file = source["file"]
    require(role, "import")
    if source["zone_hint"] == "salaries":
        require(role, "salaries")
    if source["zone_hint"] == "chantiers":
        require(role, "prevision")
    data = file.getvalue()
    suffix = validate_upload(file.name, len(data), data[:512])
    if suffix == "xlsx":
        validate_xlsx_archive(data)
    sheets = read_sheets(data, file.name)
    for frame in sheets.values():
        validate_table_shape(len(frame), len(frame.columns))
    return sheets


def _render_mapping_validation(sources, signature):
    """Écran obligatoire : vérifier/corriger l'alignement, puis valider."""
    st.header("🧩 Vérifiez l'alignement avant import")
    st.info("Étape obligatoire, comme dans Graneet : l'alignement feuilles → zones "
            "et colonnes → champs est **proposé automatiquement**. Vérifiez chaque "
            "zone, corrigez les colonnes si besoin, puis validez. "
            "**Rien n'est importé avant votre validation.**")
    memorized = (st.session_state.get("admin_settings") or {}).get("mapping_memorise") or {}
    choices, blocked = [], []
    for source in sources:
        try:
            sheets = _read_source_sheets(source)
        except Exception as exc:  # noqa: BLE001 - diagnostic affiché, pas de crash
            st.error(safe_error_message(f"Lecture {source['label']}", exc))
            blocked.append(source["label"])
            continue
        proposal = propose_workbook_mapping(sheets)
        if source["zone_hint"] and source["zone_hint"] not in proposal["zones"]:
            sheet = next(iter(sheets))
            mapping = propose_column_mapping(sheets[sheet], source["zone_hint"])
            proposal["zones"][source["zone_hint"]] = {
                "sheet": sheet, "mapping": mapping, "rows": len(sheets[sheet]),
                "diagnostic": mapping_diagnostic(sheets[sheet], source["zone_hint"], mapping)}
        if proposal["ignored_sheets"]:
            st.caption(f"{source['label']} : feuille(s) d'aide ignorée(s) : "
                       f"{', '.join(proposal['ignored_sheets'])}")
        if proposal["unassigned_sheets"]:
            st.warning(f"{source['label']} : feuille(s) non reconnue(s), à attribuer "
                       f"manuellement ci-dessous : {', '.join(proposal['unassigned_sheets'])}")
        st.subheader(source["label"])
        for zone, spec in IMPORT_ZONES.items():
            if zone == "salaries" and not can(role, "salaries"):
                continue
            proposed = proposal["zones"].get(zone)
            default_on = proposed is not None
            with st.expander(f"{'✅' if default_on else '➕'} {spec['label']}"
                             + (f" — feuille « {proposed['sheet']} », {proposed['rows']} ligne(s)"
                                if proposed else " — aucune feuille proposée"),
                             expanded=default_on):
                enabled = st.checkbox(f"Importer la zone {spec['label']}",
                                      value=default_on, key=f"map_on_{source['id']}_{zone}")
                if not enabled:
                    continue
                sheet_names = list(sheets)
                sheet = st.selectbox(
                    "Feuille source", sheet_names,
                    index=sheet_names.index(proposed["sheet"]) if proposed else 0,
                    key=f"map_sheet_{source['id']}_{zone}")
                frame = sheets[sheet]
                auto = propose_column_mapping(frame, zone)
                saved = (memorized.get(zone) or {})
                mapping = {}
                for field, field_spec in spec["fields"].items():
                    options = ["— Ne pas importer —"] + [str(c) for c in frame.columns]
                    preferred = saved.get(field) if saved.get(field) in options else auto.get(field)
                    index = options.index(preferred) if preferred in options else 0
                    chosen = st.selectbox(
                        f"{field_spec['label']}{' *' if field_spec['required'] else ''}",
                        options, index=index,
                        key=f"map_col_{source['id']}_{zone}_{field}_{sheet}")
                    mapping[field] = None if chosen == options[0] else chosen
                diag = mapping_diagnostic(frame, zone, mapping)
                if diag["ready"]:
                    st.success(diagnostic_message(frame, zone, mapping))
                else:
                    st.error(diagnostic_message(frame, zone, mapping))
                    blocked.append(f"{spec['label']} ({source['label']})")
                if diag["unmapped_columns"]:
                    st.caption("Colonnes non utilisées : " + ", ".join(diag["unmapped_columns"]))
                st.caption("Aperçu des premières lignes de la feuille :")
                st.dataframe(frame.head(5), width="stretch", hide_index=True)
                choices.append({"source_id": source["id"], "zone": zone,
                                "sheet": sheet, "mapping": mapping})
    confirmed = st.checkbox("Je vérifie cet alignement et je confirme l'import des zones cochées",
                            key="map_confirm")
    col_ok, col_cancel = st.columns(2)
    with col_ok:
        if st.button("✅ Valider l'alignement et importer", width="stretch",
                     disabled=bool(blocked) or not choices or not confirmed):
            st.session_state["validated_mapping"] = {"signature": signature, "choices": choices}
            settings = dict(st.session_state.get("admin_settings") or DEFAULT_SETTINGS)
            settings["mapping_memorise"] = {c["zone"]: c["mapping"] for c in choices}
            st.session_state["admin_settings"] = validate_settings(settings)
            audit("Validation alignement import",
                  ", ".join(sorted({IMPORT_ZONES[c['zone']]['label'] for c in choices})))
            st.rerun()
    with col_cancel:
        if st.button("Annuler cet import", width="stretch"):
            st.session_state["ignored_mapping_signature"] = signature
            st.rerun()
    if blocked:
        st.caption("Import bloqué tant que ces zones sont incomplètes : " + ", ".join(blocked)
                   + ". Corrigez les colonnes ou décochez la zone.")
    st.stop()


# --- Collecte des sources, garde de validation, cadres alignés validés ---
_mapped_frames = {}
_sources, _source_files = _pending_import_sources()
if _sources:
    _signature = _file_signature(_source_files)
    _validated = st.session_state.get("validated_mapping") or {}
    if _validated.get("signature") != _signature:
        if st.session_state.get("ignored_mapping_signature") != _signature:
            _render_mapping_validation(_sources, _signature)
    else:
        _by_id = {source["id"]: source for source in _sources}
        for choice in _validated.get("choices", []):
            source = _by_id.get(choice["source_id"])
            if source is None:
                continue
            try:
                sheets = _read_source_sheets(source)
                aligned = apply_mapping(sheets[choice["sheet"]], choice["zone"], choice["mapping"])
                _mapped_frames.setdefault(choice["zone"], []).append(aligned)
            except Exception as exc:  # noqa: BLE001
                st.error(safe_error_message(f"Alignement {IMPORT_ZONES[choice['zone']]['label']}", exc))
        if _mapped_frames:
            st.success("Alignement validé : " + ", ".join(
                f"{IMPORT_ZONES[z]['label']} ({sum(len(f) for f in frames)} ligne(s))"
                for z, frames in _mapped_frames.items()))

df = None
invoices = None
employees = None
chantiers = None
clients = None
suppliers = None
chantier_costs = None
btp_data = {m: None for m in ('achats','cautions','documents','sous_traitants','echeances','validations')}
if _mapped_frames.get("transactions"):
    # Transactions alignées et validées par l'utilisateur.
    try:
        _tx_frames = {f"Compte {i + 1}": frame for i, frame in enumerate(_mapped_frames["transactions"])}
        df = merge_accounts(_tx_frames, rules) if len(_tx_frames) > 1 else preprocess(_mapped_frames["transactions"][0], rules)
        audit("Import bancaire aligné", f"{len(df)} ligne(s)")
    except Exception as e:  # noqa: BLE001
        st.error(safe_error_message("Import bancaire", e))
elif uploaded and not _sources:
    try:
        frames = {}
        for index, file in enumerate(uploaded, start=1):
            base_name = file.name.rsplit(".", 1)[0]
            account_name = base_name if base_name not in frames else f"{base_name} ({index})"
            frames[account_name] = read_table(file)
        for name, frame in frames.items():
            detected = detect_columns(frame)
            if detected:
                st.sidebar.caption(f"Import intelligent ({name}) : colonnes reconnues "
                                   + ", ".join(f"{k} → {v}" for k, v in detected.items()))
        df = merge_accounts(frames, rules) if len(frames) > 1 else preprocess(next(iter(frames.values())), rules)
        audit("Import bancaire", f"{len(uploaded)} fichier(s), {len(df)} ligne(s)")
        rejected = pd.DataFrame(df.attrs.get("rejected_rows", []))
        if not rejected.empty:
            st.warning(f"{len(rejected)} ligne(s) ignorée(s) : montant, date ou contrepartie illisible/absente. Les totaux ne les incluent pas.")
            with st.expander("Voir les lignes ignorées"):
                st.dataframe(rejected, width="stretch", hide_index=True)
        if len(frames) > 1:
            st.info(f"{len(frames)} comptes consolidés : {', '.join(frames)}")
    except Exception as e:  # noqa: BLE001
        st.error(safe_error_message("Import bancaire", e))
elif (demo or st.session_state.get("demo")) and not _mapped_frames:
    if not st.session_state.get("demo"):
        audit("Lancement de la démonstration")
    st.session_state["demo"] = True
    df, invoices, employees, chantiers, clients, suppliers, chantier_costs = (
        frame.copy() for frame in _demo_datasets())
    st.info("Démonstration avec des données 100 % fictives, générées pour l'exemple.")

if _mapped_frames.get("salaries"):
    try:
        employees = preprocess_employees(_mapped_frames["salaries"][0].astype(str))
        audit("Import fiches salariés aligné", f"{len(employees)} ligne(s)")
    except Exception as e:  # noqa: BLE001
        st.error(safe_error_message("Import salariés", e))
elif employees_file is not None and not _sources:
    try:
        employees = preprocess_employees(read_table(employees_file, "salaries").astype(str))
        audit("Import fiches salariés", employees_file.name)
    except Exception as e:  # noqa: BLE001
        st.error(safe_error_message("Import salariés", e))

if _mapped_frames.get("clients"):
    clients = _mapped_frames["clients"][0]
elif clients_file is not None and not _sources:
    try:
        clients = read_table(clients_file)
        audit("Import répertoire clients", f"{len(clients)} ligne(s)")
    except Exception as e:  # noqa: BLE001
        st.error(safe_error_message("Import clients", e))

if _mapped_frames.get("fournisseurs"):
    suppliers = _mapped_frames["fournisseurs"][0]
elif suppliers_file is not None and not _sources:
    try:
        suppliers = read_table(suppliers_file)
        audit("Import répertoire fournisseurs", f"{len(suppliers)} ligne(s)")
    except Exception as e:  # noqa: BLE001
        st.error(safe_error_message("Import fournisseurs", e))

if clients is not None:
    try:
        clients = normalize_directory(clients, "client")
    except (KeyError, ValueError) as e:
        st.error(f"Répertoire clients invalide : {e}")
        clients = None

if suppliers is not None:
    try:
        suppliers = normalize_directory(suppliers, "fournisseur")
    except (KeyError, ValueError) as e:
        st.error(f"Répertoire fournisseurs invalide : {e}")
        suppliers = None

if _mapped_frames.get("chantiers"):
    try:
        chantiers = preprocess_chantiers(_mapped_frames["chantiers"][0])
        audit("Import chantiers aligné", f"{len(chantiers)} ligne(s)")
    except Exception as e:  # noqa: BLE001
        st.error(safe_error_message("Import chantiers", e))
        chantiers = None
elif chantiers_file is not None and not _sources:
    try:
        chantiers = preprocess_chantiers(read_table(chantiers_file, "prevision"))
        audit("Import chantiers", f"{chantiers_file.name} · {len(chantiers)} ligne(s)")
        _rej_ch = chantiers.attrs.get("rejected_rows", [])
        if _rej_ch:
            st.warning(f"chantiers : {len(_rej_ch)} ligne(s) rejetée(s), exclues des calculs.")
            with st.expander("Voir les lignes chantiers rejetées"):
                st.dataframe(pd.DataFrame(_rej_ch), width="stretch", hide_index=True)
    except Exception as e:  # noqa: BLE001
        st.error(safe_error_message("Import chantiers", e))
        chantiers = None

if chantier_costs_file is not None:
    try:
        chantier_costs = read_table(chantier_costs_file, "prevision")
        audit("Import coûts chantiers", f"{chantier_costs_file.name} · {len(chantier_costs)} ligne(s)")
    except Exception as e:  # noqa: BLE001
        st.error(safe_error_message("Import coûts chantiers", e))
        chantier_costs = None

if _mapped_frames.get("factures_clients"):
    try:
        invoices = preprocess_invoices(_mapped_frames["factures_clients"][0])
        audit("Import factures clients aligné", f"{len(invoices)} ligne(s)")
    except Exception as e:  # noqa: BLE001
        st.error(safe_error_message("Import factures", e))
elif invoices_file is not None and not _sources:
    try:
        invoices = preprocess_invoices(read_table(invoices_file))
        audit("Import factures clients", invoices_file.name)
    except Exception as e:  # noqa: BLE001
        st.error(safe_error_message("Import factures", e))

if _mapped_frames.get("factures_fournisseurs"):
    try:
        btp_data["achats"] = normalize_btp(_mapped_frames["factures_fournisseurs"][0], "achats")
        audit("Import factures fournisseurs aligné", f"{len(btp_data['achats'])} ligne(s)")
    except Exception as e:  # noqa: BLE001
        st.error(safe_error_message("Import factures fournisseurs", e))

for _mod, _file in btp_files.items():
    if _file is not None:
        try:
            btp_data[_mod] = normalize_btp(read_table(_file, "prevision"), _mod)
            audit(f"Import BTP {_mod}", f"{_file.name} · {len(btp_data[_mod])} ligne(s)")
            _rej = btp_data[_mod].attrs.get("rejected_rows", [])
            if _rej:
                st.warning(f"{_mod} : {len(_rej)} ligne(s) rejetée(s), exclues des calculs.")
                with st.expander(f"Voir les lignes rejetées ({_mod})"):
                    st.dataframe(pd.DataFrame(_rej), width="stretch", hide_index=True)
        except Exception as e:  # noqa: BLE001
            st.error(safe_error_message(f"Import {_mod}", e))
            btp_data[_mod] = None

# --- Persistance métier : sauvegarde et rechargement depuis la base ---
if df is not None and can(role, "backup"):
    with st.sidebar:
        st.header("💾 Base de données")
        if st.button("Sauvegarder les données actuelles", width="stretch"):
            require(role, "backup")
            payload = {}
            for name, frame in (("transactions", df), ("factures", invoices),
                                ("salaries", employees), ("chantiers", chantiers)):
                if frame is not None:
                    # Payload typé (dates/nombres), jamais astype(str).
                    payload[name] = frame_to_records(frame)
            ok = save_state(supabase_config(configured_secrets), "donnees-metier",
                            payload, st.session_state.get("username", ""))
            if ok is True:
                audit("Sauvegarde base de données", ", ".join(payload))
                st.success("Données sauvegardées dans la base.")
            else:
                # Erreur PostgREST affichée pour diagnostic, sans secret.
                st.warning(f"Base non configurée ou injoignable : rien n'a été sauvegardé. {ok if isinstance(ok, str) else '' }")
        # Sauvegarde locale complète, indépendante de toute base.
        _local = {name: frame_to_records(frame)
                  for name, frame in (("transactions", df), ("factures", invoices),
                                      ("salaries", employees), ("chantiers", chantiers),
                                      ("clients", clients), ("fournisseurs", suppliers),
                                      ("couts_chantiers", chantier_costs),
                                      ("achats", btp_data["achats"]), ("cautions", btp_data["cautions"]),
                                      ("documents", btp_data["documents"]),
                                      ("sous_traitants", btp_data["sous_traitants"]),
                                      ("echeances", btp_data["echeances"]),
                                      ("validations", st.session_state.get("validations_locales", btp_data["validations"])))}
        _settings = {"opening_balance": float(opening_balance),
                     "forecast": {
                         "client_delay_days": int(st.session_state.get("forecast_delay_days", 0)),
                         "revenue_change_pct": int(st.session_state.get("forecast_revenue_change", 0))}}
        _match_decisions = decisions_to_json(st.session_state.get("decisions_rapprochement", []))
        _detection_decisions = st.session_state.get("detection_decisions", {})
        require(role, "backup")
        st.download_button("⬇️ Sauvegarde locale complète (JSON)",
                           build_backup(_local, rules, st.session_state.get("username", ""),
                                        decisions=_detection_decisions, settings=_settings,
                                        match_decisions=_match_decisions),
                           file_name="daily-dash-sauvegarde.json", mime="application/json",
                           width="stretch")
        _backup_password = st.text_input(
            "Mot de passe de sauvegarde chiffrée (optionnel, 8 caractères minimum)",
            type="password", key="backup_password",
            help="Chiffrement local PBKDF2 + Fernet. Le mot de passe n'est ni stocké "
                 "ni journalisé ; sans lui, la sauvegarde chiffrée est irrécupérable.")
        if _backup_password:
            if len(_backup_password) < 8:
                st.caption("Mot de passe trop court pour chiffrer (8 caractères minimum).")
            else:
                require(role, "backup")
                st.download_button(
                    "⬇️ Sauvegarde locale chiffrée (JSON)",
                    build_backup(_local, rules, st.session_state.get("username", ""),
                                 decisions=_detection_decisions, settings=_settings,
                                 match_decisions=_match_decisions,
                                 password=_backup_password),
                    file_name="daily-dash-sauvegarde-chiffree.json",
                    mime="application/json", width="stretch")
        _restore_file = st.file_uploader("Restaurer une sauvegarde locale", type=["json"],
                                         max_upload_size=20, key="restore_backup")
        if _restore_file is not None:
            try:
                require(role, "restore")
                _raw = _restore_file.getvalue()
                validate_upload(_restore_file.name, len(_raw), _raw[:512],
                                allowed=("json",), max_bytes=MAX_BACKUP_BYTES)
                _restore_password = None
                if is_encrypted_backup(_raw):
                    _restore_password = st.text_input(
                        "Mot de passe de cette sauvegarde chiffrée", type="password",
                        key="restore_password") or None
                _payload = read_backup(_raw, password=_restore_password)
                _counts = {k: len(v) for k, v in _payload["datasets"].items() if v}
                st.caption(f"Sauvegarde du {_payload['created_at']} : {_counts}. "
                           "Intégrité vérifiée.")
                # Sauvegarde de l'état courant avant tout remplacement.
                require(role, "backup")
                st.download_button(
                    "⬇️ Sauvegarder l'état actuel avant restauration",
                    build_backup(_local, rules, st.session_state.get("username", ""),
                                 decisions=_detection_decisions, settings=_settings,
                                 match_decisions=_match_decisions),
                    file_name="daily-dash-avant-restauration.json",
                    mime="application/json", width="stretch")
                if st.checkbox("Je confirme le remplacement des données de session"):
                    if st.button("Restaurer maintenant", width="stretch"):
                        require(role, "restore")
                        # Réinjection réelle : les modules liront ces DataFrames.
                        st.session_state["restored_datasets"] = restore_datasets(_payload)
                        st.session_state["restored_rules"] = _payload.get("rules") or {}
                        st.session_state["detection_decisions"] = _payload.get("decisions") or {}
                        st.session_state["decisions_rapprochement"] = decisions_from_json(
                            _payload.get("match_decisions"))
                        st.session_state["pending_settings"] = _payload.get("settings") or {}
                        st.session_state.pop("demo", None)
                        audit("Restauration sauvegarde locale", str(_counts))
                        st.success("Sauvegarde restaurée : données réinjectées dans les modules.")
                        st.rerun()
            except ValueError as exc:
                st.error(str(exc))
        saved = load_state(supabase_config(configured_secrets), "donnees-metier")
        if saved:
            st.caption(f"Dernière sauvegarde : {str(saved.get('updated_at', ''))[:16].replace('T', ' ')} "
                       f"par {saved.get('updated_by') or 'inconnu'}")

# --- Données restaurées : priorité sur la session, sauf nouvel import explicite ---
_restored = st.session_state.get("restored_datasets")
_explicit_import = bool(_mapped_frames or workbook_file is not None or uploaded or invoices_file is not None or employees_file is not None
                        or clients_file is not None or suppliers_file is not None
                        or chantiers_file is not None or chantier_costs_file is not None
                        or any(f is not None for f in btp_files.values()))
if _restored and not _explicit_import:
    df = _restored.get("transactions") if _restored.get("transactions") is not None else df
    invoices = _restored.get("factures")
    employees = _restored.get("salaries")
    chantiers = _restored.get("chantiers")
    clients = _restored.get("clients")
    suppliers = _restored.get("fournisseurs")
    chantier_costs = _restored.get("couts_chantiers")
    for _mod in btp_data:
        if _restored.get(_mod) is not None:
            try:
                btp_data[_mod] = normalize_btp(_restored[_mod], _mod)
            except ValueError:
                btp_data[_mod] = _restored[_mod]
    if st.session_state.get("restored_rules"):
        rules = st.session_state["restored_rules"]
    st.info("📂 Données restaurées depuis la sauvegarde locale. "
            "Importez un fichier ou lancez la démonstration pour repartir sur d'autres données.")

if df is None and can(role, "restore"):
    # Restauration possible dès le démarrage, sans données préalables.
    with st.sidebar:
        st.header("💾 Restauration locale")
        _cold_file = st.file_uploader("Restaurer une sauvegarde locale", type=["json"],
                                      max_upload_size=20, key="restore_backup_cold")
        if _cold_file is not None:
            try:
                require(role, "restore")
                _cold_raw = _cold_file.getvalue()
                validate_upload(_cold_file.name, len(_cold_raw), _cold_raw[:512],
                                allowed=("json",), max_bytes=MAX_BACKUP_BYTES)
                _cold_password = None
                if is_encrypted_backup(_cold_raw):
                    _cold_password = st.text_input(
                        "Mot de passe de cette sauvegarde chiffrée", type="password",
                        key="restore_password_cold") or None
                _cold_payload = read_backup(_cold_raw, password=_cold_password)
                _cold_counts = {k: len(v) for k, v in _cold_payload["datasets"].items() if v}
                st.caption(f"Sauvegarde du {_cold_payload['created_at']} : {_cold_counts}. Intégrité vérifiée.")
                if st.checkbox("Je confirme la restauration de ces données", key="confirm_cold_restore"):
                    if st.button("Restaurer maintenant", width="stretch", key="do_cold_restore"):
                        require(role, "restore")
                        st.session_state["restored_datasets"] = restore_datasets(_cold_payload)
                        st.session_state["restored_rules"] = _cold_payload.get("rules") or {}
                        st.session_state["detection_decisions"] = _cold_payload.get("decisions") or {}
                        st.session_state["decisions_rapprochement"] = decisions_from_json(
                            _cold_payload.get("match_decisions"))
                        st.session_state["pending_settings"] = _cold_payload.get("settings") or {}
                        audit("Restauration sauvegarde locale", str(_cold_counts))
                        st.rerun()
            except ValueError as exc:
                st.error(str(exc))


# --- Back-end Admin / Paramètres : chaque bouton agit ou dit pourquoi ---
def render_admin():
    """Dashboard Admin complet, réservé au rôle admin (garde métier incluse)."""
    require(role, "admin")
    st.subheader("⚙️ Admin / Paramètres")
    st.caption("Back-end de la solution : utilisateurs, entreprise, alertes, relances, "
               "imports, sauvegarde, audit, santé et licence. "
               "Persistance honnête : l'état vit dans cette session et s'exporte en JSON ; "
               "sans base configurée, rien n'est promis comme permanent côté serveur.")
    settings = validate_settings(st.session_state.get("admin_settings") or DEFAULT_SETTINGS)

    # --- Utilisateurs et niveaux d'accès viewer / user / admin ---
    st.markdown("#### 👥 Utilisateurs et niveaux d'accès")
    st.dataframe(pd.DataFrame(public_users(users)), width="stretch", hide_index=True)
    st.caption("Viewer : consultation seule. User : travail quotidien. "
               "Admin : tout, dont cette page. Viewer et user ne voient pas l'Admin.")
    with st.form("admin_create_user"):
        new_name = st.text_input("Nouvel identifiant")
        new_role = st.selectbox("Niveau d'accès", list(ROLE_LABELS),
                                format_func=lambda r: ROLE_LABELS[r])
        new_password = st.text_input("Mot de passe initial (10 caractères minimum)", type="password")
        if st.form_submit_button("Créer l'utilisateur"):
            try:
                st.session_state["admin_users"] = create_user(users, role, new_name, new_password, new_role)
                audit("Création utilisateur", f"{new_name} ({new_role})")
                st.success(f"Utilisateur « {new_name} » créé au niveau {new_role}.")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))
    target = st.selectbox("Utilisateur à gérer", sorted(users), key="admin_target_user")
    col_role, col_disable, col_reset = st.columns(3)
    with col_role:
        chosen_role = st.selectbox("Nouveau niveau", list(ROLE_LABELS),
                                   index=list(ROLE_LABELS).index(users[target].get("role", "viewer")),
                                   format_func=lambda r: ROLE_LABELS[r], key="admin_new_role")
        if st.button("Changer le niveau", width="stretch"):
            try:
                st.session_state["admin_users"] = set_user_role(users, role, target, chosen_role)
                audit("Changement niveau utilisateur", f"{target} -> {chosen_role}")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))
    with col_disable:
        is_disabled = bool(users[target].get("disabled"))
        if st.button("Réactiver le compte" if is_disabled else "Désactiver le compte", width="stretch"):
            try:
                st.session_state["admin_users"] = set_user_disabled(users, role, target, not is_disabled)
                audit("Réactivation utilisateur" if is_disabled else "Désactivation utilisateur", target)
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))
    with col_reset:
        reset_password = st.text_input("Nouveau mot de passe (10 caractères minimum)",
                                       type="password", key="admin_reset_password")
        if st.button("Réinitialiser le mot de passe", width="stretch"):
            try:
                st.session_state["admin_users"] = reset_user_password(users, role, target, reset_password)
                audit("Réinitialisation mot de passe", target)
                st.success("Mot de passe réinitialisé (hashé, jamais affiché).")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))

    # --- Paramètres entreprise, seuils d'alerte et modèle de relance ---
    st.markdown("#### 🏢 Entreprise, alertes et relances")
    with st.form("admin_settings_form"):
        entreprise_nom = st.text_input("Nom de l'entreprise", settings["entreprise_nom"])
        entreprise_siret = st.text_input("SIRET (14 chiffres, optionnel)", settings["entreprise_siret"])
        entreprise_adresse = st.text_input("Adresse", settings["entreprise_adresse"])
        entreprise_email = st.text_input("E-mail de contact", settings["entreprise_email"])
        seuil_solde = st.number_input("Alerte si solde sous (€)", value=float(settings["seuil_solde_bas_eur"]))
        seuil_autonomie = st.number_input("Alerte si autonomie sous (mois)",
                                          value=float(settings["seuil_autonomie_mois"]), step=0.5)
        relance_delai = st.number_input("Relancer après (jours de retard)",
                                        value=int(settings["relance_delai_jours"]), min_value=1, max_value=90)
        modele_relance = st.text_area("Modèle de relance ({numero}, {montant}, {echeance})",
                                      settings["modele_relance"], height=140)
        if st.form_submit_button("Enregistrer les paramètres"):
            try:
                st.session_state["admin_settings"] = validate_settings({
                    **settings, "entreprise_nom": entreprise_nom,
                    "entreprise_siret": entreprise_siret, "entreprise_adresse": entreprise_adresse,
                    "entreprise_email": entreprise_email, "seuil_solde_bas_eur": seuil_solde,
                    "seuil_autonomie_mois": seuil_autonomie, "relance_delai_jours": relance_delai,
                    "modele_relance": modele_relance})
                audit("Paramètres entreprise/alertes", entreprise_nom or "sans nom")
                st.success("Paramètres enregistrés pour cette session (exportez la configuration pour les conserver).")
                st.rerun()
            except (ValueError, PermissionError) as exc:
                st.error(str(exc))
    if df is not None and len(df):
        current_balance = float(opening_balance) + float(df["amount"].sum())
        if current_balance < settings["seuil_solde_bas_eur"]:
            st.warning(f"⚠️ Solde {fmt_eur(current_balance)} sous le seuil d'alerte "
                       f"{fmt_eur(settings['seuil_solde_bas_eur'])}.")
        else:
            st.success(f"Solde {fmt_eur(current_balance)} au-dessus du seuil d'alerte.")

    # --- Imports : mapping mémorisé, modèles, réinitialisation ---
    st.markdown("#### 🧩 Imports et alignement mémorisé")
    memorized = settings.get("mapping_memorise") or {}
    if memorized:
        st.dataframe(pd.DataFrame([
            {"Zone": IMPORT_ZONES[z]["label"], "Champ": IMPORT_ZONES[z]["fields"][f]["label"],
             "Colonne mémorisée": source}
            for z, fields in memorized.items() if z in IMPORT_ZONES
            for f, source in fields.items() if source and f in IMPORT_ZONES[z]["fields"]]),
            width="stretch", hide_index=True)
        if st.button("Oublier le mapping mémorisé"):
            settings["mapping_memorise"] = {}
            st.session_state["admin_settings"] = validate_settings(settings)
            audit("Mapping mémorisé effacé", "")
            st.rerun()
    else:
        st.caption("Aucun mapping mémorisé : il se remplit à la première validation d'alignement.")
    st.download_button("⬇️ Classeur modèle complet (toutes les zones)",
                       template_workbook_bytes(), "daily-dash-modeles.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       key="admin_tpl_all")
    if st.button("Revalider l'alignement au prochain import"):
        st.session_state.pop("validated_mapping", None)
        st.session_state.pop("ignored_mapping_signature", None)
        st.success("Le prochain fichier repassera par l'écran de vérification.")

    # --- Sauvegarde / restauration / export de la configuration admin ---
    st.markdown("#### 💾 Sauvegarde, restauration et export")
    st.caption("La sauvegarde des données métier est dans le panneau latéral (section Base de données). "
               "Ici : la configuration Admin (utilisateurs hashés + paramètres).")
    st.download_button("⬇️ Exporter la configuration Admin (JSON)",
                       export_admin_config(users, settings), "daily-dash-admin-config.json",
                       "application/json", key="admin_export_config")
    config_file = st.file_uploader("Restaurer une configuration Admin (JSON)",
                                   type=["json"], key="admin_import_config")
    if config_file is not None and st.button("Restaurer cette configuration"):
        try:
            imported_users, imported_settings = import_admin_config(config_file.getvalue(), role)
            st.session_state["admin_users"] = imported_users
            st.session_state["admin_settings"] = imported_settings
            audit("Restauration configuration Admin", f"{len(imported_users)} utilisateur(s)")
            st.success("Configuration restaurée.")
            st.rerun()
        except (ValueError, PermissionError) as exc:
            st.error(str(exc))
    if df is not None and can(role, "export"):
        export_csv_download("⬇️ Exporter les transactions (CSV)", df,
                            "transactions_export.csv", "admin_export_tx")
    else:
        st.button("⬇️ Exporter les transactions (CSV)", disabled=True,
                  help="Aucune transaction chargée : importez un fichier ou lancez la démonstration.")

    # --- Journal d'audit de la session ---
    st.markdown("#### 🕘 Journal d'audit")
    entries = audit_for_user(st.session_state.get("audit", []))
    if entries:
        st.dataframe(pd.DataFrame(entries), width="stretch", hide_index=True)
    else:
        st.caption("Aucune action journalisée dans cette session.")

    # --- Santé système et licence, sans promesse inventée ---
    st.markdown("#### 🩺 Santé système")
    datasets = {"transactions": df, "factures clients": invoices, "salariés": employees,
                "chantiers": chantiers, "clients": clients, "fournisseurs": suppliers}
    st.dataframe(pd.DataFrame(system_health(
        datasets=datasets, audit_entries=len(entries), users=users,
        demo_mode=bool(st.session_state.get("demo")),
        database_configured=bool(supabase_config(configured_secrets)))),
        width="stretch", hide_index=True)
    st.markdown("#### 🎫 Licence / abonnement")
    st.info(f"{LICENCE_PLACEHOLDER['statut']}. Offre envisagée : {LICENCE_PLACEHOLDER['offre']}. "
            f"{LICENCE_PLACEHOLDER['paiement']}.")
    st.button("Activer une licence", disabled=True,
              help="Non branché : aucun paiement en ligne pour l'instant, "
                   "l'activation se fera à la commercialisation.")

# --- Admin accessible même sans données : le back-end ne dépend pas des imports ---
if df is None and can(role, "admin") and st.session_state.get("nav_group") == "⚙️ Admin":
    render_admin()
    st.stop()
if df is None:
    st.info("💡 Chargez votre export bancaire ou lancez la démonstration pour commencer.")
    st.stop()

with st.sidebar:
    st.header("🎛️ Filtres")
    min_date, max_date = df["date"].min().date(), df["date"].max().date()
    date_range = st.date_input("Période", [min_date, max_date], min_value=min_date, max_value=max_date)
    categories = st.multiselect("Catégories", sorted(df["category"].unique()), default=sorted(df["category"].unique()))
    # Filtres transversaux : appliqués aux vues qui connaissent chaque dimension.
    def _options(*frames_cols):
        values = set()
        for frame, col in frames_cols:
            if frame is not None and col in getattr(frame, "columns", []):
                values.update(str(v) for v in frame[col].dropna().unique() if str(v).strip())
        return sorted(values)
    _f_chantier = st.multiselect("Chantier", _options((chantiers, "chantier"), (btp_data["achats"], "chantier")))
    _f_client = st.multiselect("Client", _options((invoices, "client"), (chantiers, "client")))
    _f_fournisseur = st.multiselect("Fournisseur", _options((btp_data["achats"], "fournisseur"),
                                                            (btp_data["sous_traitants"], "raison_sociale")))
    _f_statut = st.multiselect("Statut", _options((invoices, "status"), (chantiers, "statut"),
                                                  (btp_data["achats"], "statut")))
cross_filters = {"chantier": _f_chantier, "client": _f_client,
                 "fournisseur": _f_fournisseur, "statut": _f_statut}
# Période et catégories ne deviennent des filtres transversaux que si
# l'utilisateur les resserre : par défaut, rien n'est masqué en silence.
if len(date_range) == 2 and (date_range[0] != min_date or date_range[1] != max_date):
    cross_filters["periode"] = (str(date_range[0]), str(date_range[1]))
_all_categories = sorted(df["category"].unique())
if sorted(categories) != _all_categories:
    cross_filters["categorie"] = list(categories)

start, end = pd.to_datetime(date_range[0]), pd.to_datetime(date_range[1])
filtered = df[(df["date"] >= start) & (df["date"] <= end) & (df["category"].isin(categories))]
# Transferts internes : exclus des indicateurs consolidés uniquement après
# validation manuelle explicite (onglet Transactions), jamais d'office.
_decisions = st.session_state.setdefault("detection_decisions", {})
_transfers_all = find_internal_transfers(df)
_confirmed = [t for t in _transfers_all.get("detection_id", []) if _decisions.get(t) == "confirme"]
if _confirmed:
    filtered = consolidated_transactions(filtered, _transfers_all, _decisions)
    st.caption(f"🔀 {len(_confirmed)} transfert(s) interne(s) validé(s) manuellement, "
               "exclu(s) des encaissements/décaissements consolidés (réversible dans l'onglet Transactions).")
if filtered.empty:
    st.warning("Aucune transaction sur cette sélection.")
    st.stop()

unpaid_invoices = invoices
if invoices is not None and len(invoices):
    _matched = match_invoices(df, invoices,
                              decisions=st.session_state.get("decisions_rapprochement", []))
    unpaid_invoices = _matched[~_matched["rapprochee"]].copy()
    # Paiements partiels : seul le solde restant est encore attendu.
    if "solde_restant" in unpaid_invoices.columns:
        unpaid_invoices["amount"] = unpaid_invoices["solde_restant"]
    unpaid_invoices = unpaid_invoices.drop(columns=["rapprochee", "date_encaissement"], errors="ignore")

st.caption(f"Période du {start.strftime('%d/%m/%Y')} au {end.strftime('%d/%m/%Y')} · données fictives de démonstration" if st.session_state.get("demo") else f"Période du {start.strftime('%d/%m/%Y')} au {end.strftime('%d/%m/%Y')}")
_fresh = data_freshness(df)
if _fresh["obsolete"] and not st.session_state.get("demo"):
    st.warning(f"⚠️ Données bancaires anciennes : dernière opération il y a {_fresh['jours']} jours. "
               "Les prévisions peuvent être faussées.")
k = kpis(filtered)
delta = period_delta(df, start, end)
health = health_indicators(df, unpaid_invoices, opening_balance=opening_balance)
c1, c2, c3 = st.columns(3)
c4, c5 = st.columns(2)
c1.metric("Encaissé", fmt_eur(k['received']), border=True, help="Encaissements sur la période sélectionnée.",
          delta=f"{delta['encaissements_pct']:+.1f} % vs période précédente" if delta['encaissements_pct'] is not None else None)
c2.metric("Décaissé", fmt_eur(abs(k['spent'])), border=True, help="Décaissements sur la période sélectionnée.",
          delta=f"{delta['decaissements_pct']:+.1f} % vs période précédente" if delta['decaissements_pct'] is not None else None,
          delta_color="inverse")
c3.metric("Solde net", fmt_eur(k['net']), border=True, help="Encaissé moins décaissé sur la période.")
c4.metric("Autonomie", f"{str(health['runway_mois']).replace('.', ',')} mois" if health['runway_mois'] else "—", border=True,
          help="Solde rapporté aux décaissements mensuels moyens des 3 derniers mois.")
c5.metric("Retard paiement", f"{health['retard_moyen_jours']} jours" if health['retard_moyen_jours'] else "—", border=True,
          help="Ancienneté moyenne des factures clients en retard.")

# --- Navigation claire en pilules : entrées simples, aucun onglet perdu ---
# Les 13 onglets existants sont regroupés par usage ; l'état actif est
# visible (pilule dégradée), icônes + libellés français, défilement mobile.
NAV_GROUPS = {
    "🏠 Accueil": ["🧭 Dirigeant"],
    "💶 Trésorerie": ["📈 Flux mensuels", "🧾 Catégories", "🏆 Contreparties", "📋 Transactions"],
    "🔮 Prévision": ["🔮 Prévision et alertes", "📅 Échéances"],
    "⏰ Impayés": ["⏰ Impayés", "🧾 Facturation électronique"],
    "🏗️ Chantiers": ["🏗️ Chantiers"],
    "👥 Équipe & tiers": ["👥 Salariés", "🏢 Clients & fournisseurs"],
    "🕘 Suivi": ["🕘 Historique"],
    "⚙️ Admin": ["⚙️ Admin / Paramètres"],
}
_TAB_PERMISSIONS = {
    "🔮 Prévision et alertes": "prevision", "📅 Échéances": "prevision",
    "⏰ Impayés": "impayes", "🧾 Facturation électronique": "impayes",
    "👥 Salariés": "salaries", "🏗️ Chantiers": "prevision",
    "🏢 Clients & fournisseurs": "directories", "🕘 Historique": "admin",
    "⚙️ Admin / Paramètres": "admin",
}
_visible_groups = {}
for _group, _labels in NAV_GROUPS.items():
    _visible = [label for label in _labels
                if label not in _TAB_PERMISSIONS or can(role, _TAB_PERMISSIONS[label])]
    if _visible:
        _visible_groups[_group] = _visible
if st.session_state.get("nav_group") not in _visible_groups:
    st.session_state["nav_group"] = next(iter(_visible_groups))
nav_group = st.segmented_control("Navigation", list(_visible_groups),
                                 key="nav_group", label_visibility="collapsed")
tab_labels = _visible_groups[nav_group]
tabs = dict(zip(tab_labels, st.tabs(tab_labels)))
tab_dir = tabs.get("🧭 Dirigeant")
tab_flux = tabs.get("📈 Flux mensuels")
tab_ch = tabs.get("🏗️ Chantiers")
tab_cat = tabs.get("🧾 Catégories")
tab_top = tabs.get("🏆 Contreparties")
tab_data = tabs.get("📋 Transactions")
tab_prev = tabs.get("🔮 Prévision et alertes")
tab_imp = tabs.get("⏰ Impayés")
tab_fe = tabs.get("🧾 Facturation électronique")
tab_sal = tabs.get("👥 Salariés")
tab_hist = tabs.get("🕘 Historique")
tab_ech = tabs.get("📅 Échéances")
tab_ops = tabs.get("🏢 Clients & fournisseurs")
tab_admin = tabs.get("⚙️ Admin / Paramètres")

# --- Onglet Dirigeant : synthèse, point bas, alertes ---
if tab_dir is not None:
    with tab_dir:
        st.subheader("L'essentiel en 10 secondes")
        ex = executive_summary(
            df,
            unpaid_invoices if can(role, "impayes") or can(role, "prevision") else None,
            employees if can(role, "salaries") or can(role, "prevision") else None,
            opening_balance=opening_balance,
            supplier_payments=supplier_schedule(btp_data["achats"]) if can(role, "prevision") else None,
            transfers=_transfers_all, transfer_decisions=_decisions)
        d1, d2, d3 = st.columns(3)
        d1.metric("💶 Solde", fmt_eur(ex['solde']), border=True, help="Solde d'ouverture plus mouvements importés.")
        d2.metric("⏳ Autonomie", f"{str(ex['runway_mois']).replace('.', ',')} mois" if ex['runway_mois'] else "—", border=True, help="Solde rapporté aux décaissements mensuels moyens.")
        d3.metric("🔮 Projeté 13 sem.",
                  fmt_eur(ex['solde_13_semaines']) if can(role, "prevision") else "—",
                  border=True, help="Prévision glissante, réservée aux rôles user et admin.")
        if ex["prochaine_paie"] and can(role, "salaries"):
            st.write(f"**Prochaine paie** : {ex['prochaine_paie']['montant']:,.0f} € le "
                     f"{ex['prochaine_paie']['date'].strftime('%d/%m/%Y')}".replace(",", " "))
        if ex["plus_gros_impaye"] and can(role, "impayes"):
            st.write(f"**Plus gros impayé** : {ex['plus_gros_impaye']['client']} — "
                     f"{ex['plus_gros_impaye']['montant']:,.0f} €".replace(",", " "))
        if can(role, "prevision"):
            weekly_dir = weekly_forecast_with_payroll(
                df,
                unpaid_invoices if can(role, "impayes") or can(role, "prevision") else None,
                employees if can(role, "salaries") or can(role, "prevision") else None,
                opening_balance=opening_balance,
                supplier_payments=supplier_schedule(btp_data["achats"]) if can(role, "prevision") else None,
                transfers=_transfers_all, transfer_decisions=_decisions)
            balance_chart = alt.Chart(weekly_dir).mark_area(
                line={"color": "#2563EB"}, color=alt.Gradient(
                    gradient="linear",
                    stops=[alt.GradientStop(color="#2563EB", offset=0),
                           alt.GradientStop(color="#DBEAFE", offset=1)],
                    x1=1, x2=1, y1=1, y2=0)).encode(
                x=alt.X("debut:T", title="Semaine"),
                y=alt.Y("solde_projete:Q", title="Solde projeté (€)", scale=alt.Scale(zero=False)),
                tooltip=["semaine:Q", alt.Tooltip("solde_projete:Q", format=",.0f")])
            lowest = weekly_dir.loc[weekly_dir["solde_projete"].idxmin()]
            st.altair_chart(balance_chart.properties(height=260, title="Solde projeté sur 13 semaines", background="transparent"),
                            width="stretch")
            st.caption(f"Point bas projeté : {fmt_eur(lowest['solde_projete'])} en semaine {int(lowest['semaine'])} "
                       f"({pd.Timestamp(lowest['debut']).strftime('%d/%m/%Y')}). Prévisionnel, pas un solde bancaire.")
        # --- Synthèse modules réels ; « non renseigné » quand la donnée manque ---
        # Données complètes + filtres : les cartes sont filtrées, le solde et
        # la prévision 13 semaines restent globaux (garantie lot H, testée).
        dash = executive_dashboard(
            df,
            unpaid_invoices if can(role, "impayes") else None,
            employees if can(role, "salaries") else None,
            btp_data["achats"] if can(role, "prevision") else None,
            chantiers if can(role, "prevision") else None,
            chantier_costs if can(role, "prevision") else None,
                                   opening_balance=opening_balance,
                                   filters=cross_filters, transfers=_transfers_all,
                                   transfer_decisions=_decisions)
        if dash["notice_filtres"]:
            st.info(dash["notice_filtres"])
        st.caption(f"Solde d'ouverture saisi : {fmt_eur(dash['solde_ouverture'])} · "
                   "solde estimé = ouverture + mouvements importés.")
        _sit = dash["situation_chantiers"]
        if _sit:
            st.caption(f"🏗️ Situation chantiers : {_sit['nombre']} chantier(s), "
                       f"marché total {fmt_eur(_sit['marche_total'])}, "
                       f"reste à facturer {fmt_eur(_sit['reste_a_facturer'])}, "
                       f"reste à encaisser {fmt_eur(_sit['reste_a_encaisser'])}, "
                       f"trésorerie bloquée {fmt_eur(_sit['tresorerie_bloquee'])}, "
                       f"{_sit['a_risque']} à risque.")
        else:
            st.caption("🏗️ Situation chantiers : Non renseigné (importez les chantiers).")
        e1, e2, e3 = st.columns(3)
        imp = dash["factures_clients_impayees"]
        e1.metric("⏰ Factures clients impayées",
                  fmt_eur(imp["montant"]) if imp else "Non renseigné", border=True,
                  help=f"{imp['nombre']} facture(s) en retard." if imp else "Importez les factures clients.")
        fou = dash["factures_fournisseurs_a_payer"]
        e2.metric("🛒 Fournisseurs à payer",
                  fmt_eur(fou["total"]) if fou else "Non renseigné", border=True,
                  help=f"Dont {fmt_eur(fou['en_retard'])} en retard." if fou else "Importez le module Achats.")
        sal = dash["masse_salariale_estimee"]
        e3.metric("👥 Masse salariale estimée / mois",
                  fmt_eur(sal["cout_employeur_mensuel"]) if sal else "Non renseigné", border=True,
                  help="Coût employeur estimé, pas un calcul de paie officiel." if sal else "Importez les fiches salariés.")
        if dash["chantiers_a_risque"]:
            st.subheader("🏗️ Chantiers à risque")
            for risque in dash["chantiers_a_risque"][:5]:
                st.warning(f"⚠️ {risque['chantier']} : {' ; '.join(risque['motifs'])} → onglet 🏗️ Chantiers")
        # --- Centre de notifications centralisé, trié par priorité ---
        st.subheader("🔔 Centre de notifications")
        _notifs = notifications(
            df,
            unpaid_invoices if can(role, "impayes") else None,
            employees if can(role, "salaries") else None,
            btp_data["achats"] if can(role, "prevision") else None,
            chantiers if can(role, "prevision") else None,
            chantier_costs if can(role, "prevision") else None,
            btp_data["documents"] if can(role, "prevision") else None,
            btp_data["echeances"] if can(role, "prevision") else None,
            st.session_state.get("validations_locales", btp_data["validations"])
            if can(role, "validations") else None,
                                opening_balance=opening_balance, filters=cross_filters,
                                transfers=_transfers_all, transfer_decisions=_decisions)
        if filter_notice(cross_filters):
            st.caption("Alertes limitées à la sélection filtrée ; l'alerte de "
                       "trésorerie prévisionnelle reste calculée sur les données complètes.")
        if _notifs:
            for notif in _notifs[:8]:
                icon = "🔴" if notif["priorite"] == 1 else "🟠" if notif["priorite"] == 2 else "🟡"
                st.warning(f"{icon} {notif['type']} — {notif['message']} → onglet {notif['onglet']}")
            if len(_notifs) > 8:
                with st.expander(f"Voir les {len(_notifs) - 8} autres notifications"):
                    for notif in _notifs[8:]:
                        st.write(f"• {notif['type']} — {notif['message']} → onglet {notif['onglet']}")
        else:
            st.success("✅ Aucune notification : rien à signaler sur les modules renseignés.")

# --- Onglet Flux mensuels : encaissements, décaissements, solde cumulé ---
if tab_flux is not None:
    with tab_flux:
        end_exclusive = pd.Timestamp(date_range[1]) + pd.Timedelta(days=1)
        period_transactions = df[(df["date"] >= start) & (df["date"] < end_exclusive)]
        period_opening_balance = opening_balance + float(df.loc[df["date"] < start, "amount"].sum())
        monthly_selected = monthly_cashflow(filtered)[["month", "encaissements", "decaissements"]]
        monthly_balance = monthly_cashflow(
            period_transactions, opening_balance=period_opening_balance
        )[["month", "solde_cumule"]]
        monthly = monthly_balance.merge(monthly_selected, on="month", how="left").fillna(
            {"encaissements": 0.0, "decaissements": 0.0}
        )
        monthly["net"] = monthly["encaissements"] + monthly["decaissements"]
        long = monthly.melt(id_vars="month", value_vars=["encaissements", "decaissements"], var_name="flux", value_name="montant")
        bars = alt.Chart(long).mark_bar().encode(
            x=alt.X("month:T", title="Mois"), y=alt.Y("montant:Q", title="€"),
            color=alt.Color("flux:N", title=""), tooltip=["month:T", "flux:N", alt.Tooltip("montant:Q", format=",.0f")],
        )
        line = alt.Chart(monthly).mark_line(point=True, color="#111").encode(
            x="month:T", y=alt.Y("solde_cumule:Q", title="Solde cumulé (€)"),
            tooltip=["month:T", alt.Tooltip("solde_cumule:Q", format=",.0f")],
        )
        st.altair_chart((bars + line).properties(height=380), width="stretch")
        show(monthly)

# --- Onglet Catégories : répartition des charges et produits ---
if tab_cat is not None:
    with tab_cat:
        cats = by_category(filtered)
        chart = alt.Chart(cats).mark_bar().encode(
            x=alt.X("abs_total:Q", title="Montant absolu (€)"),
            y=alt.Y("category:N", sort="-x", title=""),
            color=alt.condition(alt.datum.total > 0, alt.value("#2ca02c"), alt.value("#d62728")),
            tooltip=["category:N", alt.Tooltip("total:Q", format=",.0f"), "operations:Q"],
        )
        st.altair_chart(chart.properties(height=360), width="stretch")
        charges = cats[cats["total"] < 0].copy()
        if not charges.empty:
            donut = alt.Chart(charges).mark_arc(innerRadius=70, outerRadius=130).encode(
                theta=alt.Theta("abs_total:Q", title="Charges (€)"),
                color=alt.Color("category:N", title="Catégorie",
                                scale=alt.Scale(scheme="tableau20")),
                tooltip=["category:N", alt.Tooltip("abs_total:Q", format=",.0f")])
            st.altair_chart(donut.properties(height=360, title="Répartition des charges par catégorie"),
                            width="stretch")
        show(cats.drop(columns="abs_total")[["category", "total", "operations"]])

# --- Onglet Contreparties : principaux clients et fournisseurs ---
if tab_top is not None:
    with tab_top:
        top = top_counterparties(filtered, n=10)
        top_chart = alt.Chart(top).mark_bar(cornerRadiusEnd=4).encode(
            x=alt.X("total:Q", title="Total (€)"),
            y=alt.Y("counterparty:N", sort="-x", title=""),
            color=alt.condition(alt.datum.total > 0, alt.value("#16A34A"), alt.value("#DC2626")),
            tooltip=["counterparty:N", alt.Tooltip("total:Q", format=",.0f"), "operations:Q"])
        st.altair_chart(top_chart.properties(height=360, title="Top 10 des contreparties (vert : encaissements, rouge : décaissements)"),
                        width="stretch")
        show(top.drop(columns="abs_total")[["counterparty", "total", "operations", "category"]])

# --- Onglet Prévision : 13 semaines, scénarios, charges récurrentes, anomalies ---
if tab_prev is not None:
  with tab_prev:
    st.subheader("Prévision de trésorerie")
    st.caption("⚠️ Projections estimées à partir des données importées, pas des soldes bancaires garantis. "
               "Hypothèses : moyennes des 3 derniers mois ; créances attendues comptées une seule fois "
               "(max entre moyenne et factures à échoir, factures déjà encaissées exclues) ; "
               "paie programmée le 28 si salariés chargés, exclue de la moyenne historique.")
    _scenarios = forecast_scenarios(df, unpaid_invoices, employees, opening_balance=opening_balance, supplier_payments=supplier_schedule(btp_data["achats"]), transfers=_transfers_all, transfer_decisions=_decisions)
    if _scenarios["avertissement"]:
        st.warning("⚠️ " + _scenarios["avertissement"])
    _qualite = forecast_quality_report(
        df, unpaid_invoices, supplier_schedule(btp_data["achats"]))
    _q1, _q2, _q3, _q4 = st.columns(4)
    _q1.metric("Flux datés", _qualite["transactions"]["dates"])
    _q2.metric("Non datés (€)", _qualite["transactions"]["montant_non_date"])
    _q3.metric("Dates invalides", _qualite["transactions"]["dates_invalides"])
    _q4.metric("À confirmer", _qualite["transactions"]["a_confirmer"])
    st.caption("Échéances individuelles datées et flux récurrents sont distingués ; "
               "les montants sans date n'entrent dans aucun jour précis. "
               f"Encaissements non datés : {_qualite['encaissements_non_dates']:,.0f} € ; "
               f"décaissements non datés : {_qualite['decaissements_non_dates']:,.0f} €."
               .replace(",", " "))
    if _qualite["anomalies"]:
        with st.expander("Anomalies de prévision consultables"):
            show(pd.DataFrame(_qualite["anomalies"]))
    st.subheader("Scénarios à 13 semaines (estimations)")
    _sc_rows = []
    for _name, _label in (("prudent", "Prudent"), ("realiste", "Réaliste"), ("optimiste", "Optimiste")):
        _sc = _scenarios[_name]
        _sc_rows.append({"Scénario": _label,
                         "Solde estimé à 13 semaines (€)": _sc["solde_final_estime"],
                         "Hypothèses": _sc["hypotheses"]})
    show(pd.DataFrame(_sc_rows))
    with st.expander("Décomposition des flux utilisés par la prévision"):
        _bd = forecast_breakdown(df, unpaid_invoices, employees, opening_balance=opening_balance,
                                 supplier_due=supplier_due(btp_data['achats']), transfers=_transfers_all, transfer_decisions=_decisions)
        _labels = {
            "solde_ouverture": "Solde d'ouverture saisi (€)",
            "solde_actuel_estime": "Solde actuel estimé, ouverture + mouvements (€)",
            "encaissements_historiques_12_semaines": "Encaissements historiques, 12 semaines (€)",
            "encaissements_recurrents_hebdomadaires": "Encaissements récurrents prévisionnels, par semaine (€)",
            "factures_clients_a_echoir": "Factures clients à échoir, solde restant (€)",
            "factures_deja_encaissees_exclues": "Factures déjà encaissées, exclues de la prévision (€)",
            "decaissements_recurrents_12_semaines_hors_paie": "Décaissements récurrents, 12 semaines hors paie (€)",
            "salaires_charges_mensuels_estimes": "Salaires et charges, coût employeur mensuel estimé (€)",
            "depenses_exceptionnelles_12_semaines": "Dépenses exceptionnelles détectées, 12 semaines (€)",
        }
        show(pd.DataFrame([{"Flux": _labels[k], "Montant": _bd[k]} for k in _labels]))
        st.caption("Échéances fournisseurs : " + _bd["echeances_fournisseurs_note"])
        st.caption("Transferts internes : " + _bd["transferts_internes_valides_exclus"]["note"]
                   + f" ({_bd['transferts_internes_valides_exclus']['nombre']} transfert(s), "
                   + f"{_bd['transferts_internes_valides_exclus']['montant']:,.0f} €)".replace(",", " "))
    show(forecast_with_schedule(df, unpaid_invoices, opening_balance=opening_balance))
    st.subheader("Prévision glissante sur 13 semaines et scénarios")
    st.caption("Le standard des outils de cash management : simulez un retard de paiement client "
               "ou une baisse d'activité et voyez l'effet immédiat sur le solde projeté.")
    sc1, sc2 = st.columns(2)
    delay = sc1.slider("Retard de paiement client (jours)", 0, 60, step=5, key="forecast_delay_days")
    change = sc2.slider("Variation des encaissements (%)", -50, 50, step=5, key="forecast_revenue_change")
    weekly = weekly_forecast_with_payroll(df, unpaid_invoices, employees,
                                          client_delay_days=delay, revenue_change_pct=change,
                                          opening_balance=opening_balance,
                                          supplier_payments=supplier_schedule(btp_data["achats"]),
                                          transfers=_transfers_all, transfer_decisions=_decisions)
    st.caption("Encaissements et décaissements moyens : moyenne hebdomadaire des 12 dernières semaines, "
               "donc constante par construction. Les variations viennent des factures à échoir et de la paie programmée.")
    if employees is not None:
        st.caption("Paie incluse : le coût employeur mensuel est programmé chaque semaine contenant le 28 du mois.")
    chart = alt.Chart(weekly).mark_area(opacity=0.25, color="#2563EB").encode(
        x=alt.X("debut:T", title="Semaine"), y=alt.Y("solde_projete:Q", title="Solde projeté (€)", scale=alt.Scale(zero=False)))
    line = alt.Chart(weekly).mark_line(point=True, color="#2563EB").encode(
        x="debut:T", y="solde_projete:Q",
        tooltip=["semaine:Q", alt.Tooltip("flux_net:Q", format=",.0f"),
                 alt.Tooltip("solde_projete:Q", format=",.0f")])
    zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#DC2626", strokeDash=[4, 4]).encode(y="y:Q")
    st.altair_chart((chart + line + zero).properties(height=340), width="stretch")
    if (weekly["solde_projete"] < 0).any():
        first_negative = weekly.loc[weekly["solde_projete"] < 0, "semaine"].iloc[0]
        st.error(f"⚠️ Tension de trésorerie : le solde projeté devient négatif en semaine {first_negative}.")
    else:
        st.success("Aucune tension de trésorerie détectée sur les 13 prochaines semaines dans ce scénario.")
    show(weekly)
    st.subheader("Charges récurrentes")
    st.caption("Charges présentes sur au moins 3 mois, avec l'écart du dernier mois par rapport à la moyenne.")
    rec = recurring_charges(filtered)
    if not rec.empty:
        show(rec)
    else:
        st.info("Aucune charge récurrente détectée.")
    st.subheader("Opérations inhabituelles")
    st.caption("Montants supérieurs à 3 fois la médiane de leur catégorie, à vérifier.")
    an = anomalies(filtered)
    if not an.empty:
        show(an)
    else:
        st.success("Aucune opération inhabituelle détectée.")

# --- Onglet Impayés : rapprochement, relances, plan de recouvrement ---
if tab_imp is not None:
  with tab_imp:
    if invoices is None:
        st.info("Chargez un fichier de factures clients (client, montant TTC, date d'échéance, statut) "
                "dans la barre latérale pour suivre les impayés, ou lancez la démonstration.")
    else:
        matched = match_invoices(df, invoices,
                                 decisions=st.session_state.get("decisions_rapprochement", []))
        unpaid = matched[~matched["rapprochee"]].drop(columns=["rapprochee", "date_encaissement"])
        st.caption(f"Rapprochement automatique : {int(matched['rapprochee'].sum())} facture(s) "
                   f"retrouvée(s) dans les encaissements bancaires, exclue(s) des impayés ci-dessous. "
                   "Un rapprochement approximatif n'est pas une validation comptable : "
                   "les cas douteux sont signalés « À vérifier ».")
        _cols = [c for c in ("invoice", "client", "due_date", "montant_initial",
                             "montant_declare_regle", "montant_encaisse", "montant_regle",
                             "solde_restant", "statut_libelle") if c in matched.columns]
        st.subheader("Rapprochement des factures")
        show(matched[_cols])
        _a_verifier = matched[matched["statut_rapprochement"] == "a_valider"]
        if len(_a_verifier):
            st.warning(f"⚠️ {len(_a_verifier)} facture(s) à vérifier manuellement : "
                       "encaissement supérieur au restant ou pouvant solder plusieurs factures. "
                       "Aucun montant n'a été comptabilisé pour ces candidats.")
            for _row_idx, (_, _row) in enumerate(_a_verifier.iterrows()):
                for _alerte in _row.get("alertes_rapprochement", []) or []:
                    st.caption(f"⚠️ {_row['client']} : {_alerte}")
                for _cand_idx, _cand in enumerate(_row["paiements_a_rapprocher"]):
                    _compte = f", compte {_cand['compte']}" if _cand.get("compte") else ""
                    st.caption(f"{_row['client']} — candidat {_cand['montant']:,.2f} € "
                               f"le {pd.Timestamp(_cand['date']).strftime('%d/%m/%Y')} "
                               f"({_cand['contrepartie']}{_compte}) : {_cand['motif']}.")
                    if can(role, "validations"):
                        # Clé unique par facture + candidat + transaction + occurrence.
                        _k = widget_key("", _row_idx, invoice_key(_row), _cand, _cand_idx)
                        _b1, _b2 = st.columns(2)
                        if _b1.button("✅ Affecter à cette facture", key=f"aff-{_k}"):
                            require(role, "validations")
                            _dec = st.session_state.setdefault("decisions_rapprochement", [])
                            _dec.append(make_decision("affecter", invoice_key(_row),
                                                      _cand["date"], _cand["montant"],
                                                      _cand["contrepartie"], _cand["motif"],
                                                      account=_cand.get("compte", ""),
                                                      source_ref=_cand.get("reference_source", ""),
                                                      transaction_id=_cand.get("transaction_id", "")))
                            audit("Rapprochement manuel", f"{_row['client']} {_cand['montant']:.2f} €")
                            st.rerun()
                        if _b2.button("🚫 Rejeter ce candidat", key=f"rej-{_k}"):
                            require(role, "validations")
                            _dec = st.session_state.setdefault("decisions_rapprochement", [])
                            _dec.append(make_decision("rejeter", invoice_key(_row),
                                                      _cand["date"], _cand["montant"],
                                                      _cand["contrepartie"], _cand["motif"],
                                                      account=_cand.get("compte", ""),
                                                      source_ref=_cand.get("reference_source", ""),
                                                      transaction_id=_cand.get("transaction_id", "")))
                            audit("Candidat rapprochement rejeté",
                                  f"{_row['client']} {_cand['montant']:.2f} €")
                            st.rerun()
        with st.expander("Historique des paiements rapprochés par facture"):
            for _row_idx, (_, _row) in enumerate(matched.iterrows()):
                for _pay_idx, _pay in enumerate(_row["paiements"]):
                    _tag = " (manuel)" if _pay.get("manuel") else ""
                    st.caption(f"{_row['client']} ({_row['statut_libelle']}) — "
                               f"{pd.Timestamp(_pay['date']).strftime('%d/%m/%Y')} : "
                               f"{_pay['montant']:,.2f} €{_tag}")
                    if can(role, "validations"):
                        # Clé unique par facture + paiement + transaction + occurrence.
                        _k = widget_key("", _row_idx, invoice_key(_row), _pay, _pay_idx)
                        if st.button("↩️ Désaffecter (corriger)", key=f"des-{_k}"):
                            require(role, "validations")
                            _dec = st.session_state.setdefault("decisions_rapprochement", [])
                            _dec.append(make_decision("desaffecter", invoice_key(_row),
                                                      _pay["date"], _pay["montant"],
                                                      _pay["contrepartie"],
                                                      account=_pay.get("compte", ""),
                                                      source_ref=_pay.get("reference_source", ""),
                                                      transaction_id=_pay.get("transaction_id", "")))
                            audit("Désaffectation rapprochement",
                                  f"{_row['client']} {_pay['montant']:.2f} €")
                            st.rerun()
            if st.session_state.get("decisions_rapprochement") and can(role, "validations"):
                st.caption(f"{len(st.session_state['decisions_rapprochement'])} décision(s) "
                           "manuelle(s) de rapprochement en session, réversibles.")
                if st.button("Réinitialiser les décisions manuelles",
                             key="impayes-reset-decisions"):
                    require(role, "validations")
                    st.session_state["decisions_rapprochement"] = []
                    st.rerun()
        summary = overdue_summary(unpaid)
        i1, i2, i3 = st.columns(3)
        i1.metric("Factures impayées", summary["overdue_count"])
        i2.metric("Montant impayé", f"{summary['overdue_amount']:,.0f} €")
        i3.metric("À encaisser sous 30 jours", f"{summary['upcoming_30d_amount']:,.0f} €")
        st.subheader("Impayés par client")
        if len(summary["by_client"]):
            pie = alt.Chart(summary["by_client"]).mark_arc(innerRadius=60, outerRadius=120).encode(
                theta=alt.Theta("total:Q", title="Impayé (€)"),
                color=alt.Color("client:N", title="Client", scale=alt.Scale(scheme="category10")),
                tooltip=["client:N", alt.Tooltip("total:Q", format=",.0f"), "factures:Q"])
            st.altair_chart(pie.properties(height=340, title="Part de chaque client dans les impayés"),
                            width="stretch")
        show(summary["by_client"])
        st.subheader("Factures en retard, de la plus ancienne à la plus récente")
        show(summary["overdue"])
        st.subheader("🎯 Plan de recouvrement : prochaine action par client")
        show(collection_plan(unpaid)[["client", "montant_du", "prochaine_action", "niveau", "factures", "retard_max_jours"]])
        st.subheader("✉️ Relances clients générées automatiquement")
        st.caption("Une lettre par client en retard, ton adapté à l'ancienneté : "
                   "courtoise jusqu'à 15 jours, ferme jusqu'à 45 jours, mise en demeure au-delà.")
        for _rel_idx, (client, letter) in enumerate(all_reminders(unpaid).items()):
            with st.expander(f"Relance — {client}"):
                st.text(letter)
                require(role, "impayes")
                st.download_button("⬇️ Télécharger la lettre", letter,
                                   file_name=f"relance-{client}.txt",
                                   key=f"relance-{_rel_idx}-{client}")

# --- Onglet Salariés : fiches, contrôles, masse salariale, alertes contrats ---
if tab_sal is not None:
    with tab_sal:
        if employees is None:
            st.info("Chargez un fichier de fiches salariés dans la barre latérale, ou lancez la démonstration.")
        else:
            summary = payroll_summary(employees)
            s1, s2, s3, s4 = st.columns(4)
            s1.metric("Effectif", summary["effectif"])
            s2.metric("Masse salariale brute / mois", f"{summary['brut_mensuel']:,.0f} €")
            s3.metric("Coût employeur / mois (estimé)", f"{summary['cout_employeur_mensuel']:,.0f} €")
            s4.metric("Coût employeur / an (estimé)", f"{summary['cout_employeur_annuel']:,.0f} €")
            st.caption("Coût employeur estimé avec 42 % de charges patronales sur le brut, à ajuster selon les exonérations.")
            st.subheader("Contrôle des fiches salariés")
            issues = validate_employees(employees)
            if issues.empty:
                st.success("Aucune anomalie détectée : salaires, NIR, IBAN et contrats cohérents.")
            else:
                show(issues)
            st.subheader("Alertes RH")
            alerts = contract_alerts(employees)
            if alerts.empty:
                st.success("Aucune alerte : pas de fin de contrat proche ni de période d'essai en cours.")
            else:
                show(alerts)
            by_poste = employees.groupby("poste")["salaire_brut"].sum().reset_index()
            payroll_pie = alt.Chart(by_poste).mark_arc(innerRadius=60, outerRadius=120).encode(
                theta=alt.Theta("salaire_brut:Q", title="Masse salariale brute (€)"),
                color=alt.Color("poste:N", title="Poste", scale=alt.Scale(scheme="tableau10")),
                tooltip=["poste:N", alt.Tooltip("salaire_brut:Q", format=",.0f")])
            st.altair_chart(payroll_pie.properties(height=340, title="Masse salariale brute par poste"),
                            width="stretch")
            st.subheader("📁 Dossiers salariés : complétude documentaire")
            st.caption("Contrat signé, pièce d'identité, RIB, Carte Vitale, visite médicale, formation sécurité.")
            if btp_data["documents"] is not None:
                _docs = btp_data["documents"]
                _sal = _docs[_docs["type_entite"].astype(str).str.lower().str.contains("salar")]
                show(documents_analysis(_sal)) if len(_sal) else st.info(
                    "Documents salariés non renseignés dans l'import Documents (type_entite = salarie).")
            elif st.session_state.get("demo"):
                demo_banner()
                show(document_completeness(DEMO_SALARIE_DOCS, SALARIE_DOCS))
            else:
                st.info("Documents salariés non renseignés : importez le fichier Documents (module BTP).")
            st.caption("L'historique complet des actions est dans l'onglet 🕘 Historique.")
            st.subheader("Effectif (données sensibles masquées)")
            display = employees.copy()
            display["nir"] = display["nir"].astype(str).str.replace(r"^(\d{5})\d+(\d{2})$", r"\1*****\2", regex=True)
            display["iban"] = display["iban"].astype(str).str.replace(r"^(.{4}).*(.{4})$", r"\1 **** **** \2", regex=True)
            show(display)

# --- Onglet Chantiers : budgets, documents, cautions, sous-traitants ---
if tab_ch is not None:
    with tab_ch:
        if chantiers is None:
            st.info("Lancez la démonstration pour voir la trésorerie par chantier.")
        else:
            analysis = chantier_analysis(chantiers)
            ch1, ch2, ch3 = st.columns(3)
            ch1.metric("Reste à facturer", f"{analysis['reste_a_facturer'].sum():,.0f} €".replace(",", " "))
            ch2.metric("Reste à encaisser", f"{analysis['reste_a_encaisser'].sum():,.0f} €".replace(",", " "))
            ch3.metric("Trésorerie bloquée (encaissements + retenues)",
                       f"{analysis['tresorerie_bloquee'].sum():,.0f} €".replace(",", " "))
            chantier_long = analysis.melt(
                id_vars="chantier", value_vars=["facture", "reste_a_facturer"],
                var_name="part", value_name="montant")
            chantier_long["part"] = chantier_long["part"].map(
                {"facture": "Déjà facturé", "reste_a_facturer": "Reste à facturer"})
            stacked = alt.Chart(chantier_long).mark_bar(cornerRadiusEnd=3).encode(
                x=alt.X("montant:Q", title="Montant du marché (€)", stack="zero"),
                y=alt.Y("chantier:N", sort="-x", title=""),
                color=alt.Color("part:N", title="",
                                scale=alt.Scale(domain=["Déjà facturé", "Reste à facturer"],
                                                range=["#2563EB", "#93C5FD"])),
                tooltip=["chantier:N", "part:N", alt.Tooltip("montant:Q", format=",.0f")])
            st.altair_chart(stacked.properties(height=340, title="Avancement de facturation par chantier"),
                            width="stretch")
            st.subheader("📁 Dossiers chantiers : complétude documentaire")
            st.caption("Marché signé, ordre de service, assurance, plan de prévention, caution, PV de réception, DGD.")
            if btp_data["documents"] is not None:
                show(documents_analysis(btp_data["documents"]))
            elif st.session_state.get("demo"):
                demo_banner()
                show(document_completeness(DEMO_CHANTIER_DOCS, CHANTIER_DOCS))
            else:
                st.info("Documents non renseignés : importez le fichier Documents (module BTP).")
            st.subheader("🔒 Cautions et retenues de garantie")
            if btp_data["cautions"] is not None:
                show(caution_alerts(btp_data["cautions"].to_dict("records")).rename(
                    columns={"statut": "statut_caution"}))
                show(btp_data["cautions"])
            elif st.session_state.get("demo"):
                demo_banner()
                show(caution_alerts(DEMO_CAUTIONS).rename(columns={"statut": "statut_caution"}))
            else:
                st.info("Cautions non renseignées : importez le fichier Cautions (module BTP).")
            st.subheader("🛒 Achats et bons de commande")
            if btp_data["achats"] is not None:
                _ach = achats_analysis(btp_data["achats"])
                _due = supplier_due(btp_data["achats"])
                if _due:
                    st.metric("Factures fournisseurs non réglées", fmt_eur(_due["total"]),
                              help=f"Dont {fmt_eur(_due['en_retard'])} en retard d'échéance "
                                   f"et {fmt_eur(_due.get('non_date', 0))} sans échéance "
                                   "renseignée (non daté, hors prévision datée).")
                    if _due.get("non_date"):
                        st.warning(f"{_due['lignes_non_datees']} facture(s) fournisseur "
                                   f"sans échéance : {fmt_eur(_due['non_date'])} non datés, "
                                   "à dater dans le fichier source.")
                show(_ach)
            elif st.session_state.get("demo"):
                demo_banner()
                show(purchase_summary(DEMO_ACHATS).rename(columns={"facture": "facture_achat"}))
            else:
                st.info("Achats non renseignés : importez le fichier Achats (module BTP).")
            st.subheader("👷 Sous-traitants : documents à valider")
            st.caption("Kbis, URSSAF, assurance décennale, contrat, agrément, attestation de vigilance. "
                       "Un dossier incomplet = risque juridique et de paiement direct.")
            if btp_data["sous_traitants"] is not None:
                show(sous_traitants_analysis(btp_data["sous_traitants"]))
            elif st.session_state.get("demo"):
                demo_banner()
                show(document_completeness(DEMO_SOUS_TRAITANTS, SOUS_TRAITANT_DOCS))
            else:
                st.info("Sous-traitants non renseignés : importez le fichier Sous-traitants (module BTP).")
            st.caption("Indicateurs de gestion et de pilotage, calculés depuis vos imports : "
                       "ce ne sont pas des indicateurs comptables certifiés.")
            st.subheader("🧪 Contrôle qualité BTP")
            _costs_q = None
            if chantier_costs is not None and not chantier_costs.empty:
                try:
                    _costs_q = chantier_cost_control(chantier_costs)
                except Exception:
                    _costs_q = None
            _quality = btp_quality_report(
                chantiers, btp_data["achats"], btp_data["cautions"],
                btp_data["sous_traitants"], btp_data["documents"], _costs_q)
            _resume = _quality["resume"]
            q1, q2, q3, q4 = st.columns(4)
            q1.metric("Lignes importées / valides",
                      f"{_resume['lignes_importees']} / {_resume['lignes_valides']}")
            q2.metric("Lignes rejetées", _resume["lignes_rejetees"])
            q3.metric("Montants invalides / négatifs",
                      f"{_resume['montants_invalides']} / {_resume['montants_negatifs']}")
            q4.metric("Factures sans échéance",
                      f"{_resume['factures_sans_echeance']} · "
                      f"{fmt_eur(_resume['montant_non_date'])}")
            st.caption(f"Dates invalides : {_resume['dates_invalides']} · "
                       f"Incohérences entre modules : {_resume['incoherences']}. "
                       "Aucune ligne n'est corrigée ou supprimée en silence.")
            if _quality["anomalies"]:
                with st.expander(f"Voir les anomalies ({len(_quality['anomalies'])})"):
                    st.dataframe(pd.DataFrame(_quality["anomalies"]),
                                 width="stretch", hide_index=True)
            for _issue in coherence_report(analysis, btp_data["achats"], btp_data["cautions"],
                                           btp_data["sous_traitants"], btp_data["documents"]):
                st.warning("Cohérence entre modules : " + _issue)
            _sel = st.selectbox("Consulter un chantier", list(analysis["chantier"]), key="chantier_detail")
            _costs = None
            if chantier_costs is not None and not chantier_costs.empty:
                try:
                    _costs = chantier_cost_control(chantier_costs)
                except Exception:
                    _costs = None
            _fiche = chantier_fiche(_sel, analysis, _costs, btp_data["achats"],
                                    btp_data["cautions"], btp_data["documents"])
            st.write({k: ("Non renseigné" if v is None else v)
                      for k, v in _fiche.items() if v not in ([], "")})
            if _fiche["incoherences"]:
                st.warning("Incohérences du chantier : " + " ; ".join(_fiche["incoherences"]))
            show(analysis.rename(columns={"facture": "facture_ch"})[["chantier", "tresorerie_bloquee",
                 "reste_a_facturer", "reste_a_encaisser", "client", "marche", "facture_ch",
                 "encaisse", "retenue", "avancement", "pct_facture"]])

# --- Onglet Historique : actions par utilisateur, horodatées à la seconde ---
if tab_hist is not None:
    with tab_hist:
        st.subheader("Historique des actions par utilisateur")
        try:
            shared = fetch_audit(supabase_config(dict(st.secrets)))
        except Exception:
            shared = []
        if shared:
            st.caption("Historique permanent et partagé (base Supabase), horodaté à la seconde.")
            entries = shared
        else:
            st.caption("Chaque action est horodatée à la seconde. Journal de session : "
                       "branchez Supabase (SUPABASE_URL et SUPABASE_KEY dans les secrets) "
                       "pour un historique permanent et partagé.")
            entries = st.session_state.get("audit", [])
        users_seen = ["Tous"] + sorted({e["utilisateur"] for e in entries})
        selected = st.selectbox("Utilisateur", users_seen)
        history = audit_for_user(entries, selected)
        if history:
            show(pd.DataFrame(history))
        else:
            st.info("Aucune action enregistrée pour le moment.")

# --- Onglet Échéances : obligations administratives, dépenses bureau, validations ---
if tab_ech is not None:
    with tab_ech:
        st.subheader("📅 Échéances administratives")
        st.caption("URSSAF, TVA, paie, assurances, contrôles : rien ne doit être découvert au dernier moment.")
        if btp_data["echeances"] is not None:
            show(admin_deadlines(btp_data["echeances"].to_dict("records")))
        elif st.session_state.get("demo"):
            demo_banner()
            show(admin_deadlines(DEMO_ECHEANCES))
        else:
            st.info("Échéances non renseignées : importez le fichier Échéances (module BTP).")
        st.subheader("🏢 Dépenses du bureau")
        st.caption("Loyer, énergie, télécoms, fournitures, assurances, frais bancaires, "
                   "restauration et transport : le coût de fonctionnement du bureau, "
                   "avec la tendance du dernier mois par rapport à la moyenne.")
        office = office_expenses(filtered)
        if office.empty:
            st.info("Aucune dépense de bureau détectée dans la sélection.")
        else:
            st.metric("Coût mensuel moyen du bureau",
                      f"{abs(office['moyenne_mensuelle'].sum()):,.0f} €".replace(",", " "))
            office_chart = alt.Chart(office).mark_bar(cornerRadiusEnd=4).encode(
                x=alt.X("moyenne_mensuelle:Q", title="Moyenne mensuelle (€)"),
                y=alt.Y("poste_depense:N", sort="x", title=""),
                color=alt.Color("poste_depense:N", legend=None, scale=alt.Scale(scheme="tableau10")),
                tooltip=["poste_depense:N", alt.Tooltip("moyenne_mensuelle:Q", format=",.0f"),
                         alt.Tooltip("tendance_pct:Q", format="+.1f")])
            st.altair_chart(office_chart.properties(height=300), width="stretch")
            show(office)
        st.subheader("✅ Validations internes en attente")
        st.caption("Demandes d'achat, locations, congés : qui demande, combien, depuis quand, qui valide.")
        if btp_data["validations"] is not None:
            _val = st.session_state.setdefault("validations_locales",
                                               btp_data["validations"].copy())
            show(_val)
            _pend = _val[_val["statut"].astype(str).str.lower().str.contains("attente")]
            if not can(role, "validations"):
                st.caption("Validation réservée aux rôles user et admin.")
            for _i, _r in (_pend.iterrows() if can(role, "validations") else []):
                _c1, _c2, _c3 = st.columns([3, 1, 1])
                _c1.write(f"**{_r['libelle']}** · {_r.get('demandeur') or ''} · "
                          f"{fmt_eur(_r['montant']) if pd.notna(_r.get('montant')) else 'sans montant'}")
                if _c2.button("Valider", key=f"val_ok_{_i}"):
                    require(role, "validations")
                    _val.at[_i, "statut"] = "validée"
                    _val.at[_i, "historique"] = f"{_val.at[_i, 'historique'] or ''} Validée par {st.session_state.get('username', '')}.".strip()
                    audit("Validation interne validée", str(_r["libelle"]))
                    st.rerun()
                if _c3.button("Refuser", key=f"val_no_{_i}"):
                    require(role, "validations")
                    _val.at[_i, "statut"] = "refusée"
                    _val.at[_i, "historique"] = f"{_val.at[_i, 'historique'] or ''} Refusée par {st.session_state.get('username', '')}.".strip()
                    audit("Validation interne refusée", str(_r["libelle"]))
                    st.rerun()
            if _pend.empty:
                st.success("Aucune validation en attente.")
        elif st.session_state.get("demo"):
            demo_banner()
            queue = validation_queue(DEMO_VALIDATIONS)
            if queue.empty:
                st.success("Aucune validation en attente.")
            else:
                show(queue)
        else:
            st.info("Validations non renseignées : importez le fichier Validations (module BTP).")

# --- Onglet Transactions : détail filtrable et export ---
# --- Onglet Facturation électronique : suivi fictif, aucune transmission ---
if tab_fe is not None:
  with tab_fe:
    st.subheader("Facturation électronique — préparation échéance PME")
    # Avertissement honnête : démonstration, pas une conformité réglementaire.
    st.info(f"Données fictives de démonstration. Aucune facture réelle n'est transmise "
            f"et ce suivi ne vaut pas conformité réglementaire. "
            f"Échéance d'émission PME : {ECHEANCE_PME.strftime('%d/%m/%Y')} "
            f"({jours_avant_echeance()} jours).")
    # Cartes par statut : nombre et montant TTC fictifs.
    _resume_fe = resume_par_statut()
    _cols_fe = st.columns(len(STATUTS))
    for _col_fe, _statut_fe in zip(_cols_fe, STATUTS):
        _col_fe.metric(_statut_fe.capitalize(),
                       fmt_eur(_resume_fe[_statut_fe]["montant_ttc"]),
                       border=True,
                       help=f"{_resume_fe[_statut_fe]['nombre']} facture(s) fictive(s)")
    # Tableau détaillé avec plateforme agréée de démonstration.
    show(pd.DataFrame(DEMO_FACTURES_ELECTRONIQUES).rename(columns={
        "numero": "Numéro", "client": "Client", "montant_ttc": "Montant TTC (€)",
        "date_emission": "Date d'émission", "statut": "Statut",
        "plateforme_agreee": "Plateforme agréée"}))


if tab_data is not None:
    with tab_data:
        show(filtered.sort_values("date", ascending=False))
        st.divider()
        st.subheader("🔍 Doublons et transferts internes à valider")
        st.caption("Détection uniquement : aucune transaction n'est supprimée ni exclue "
                   "des indicateurs sans votre validation explicite. Décisions conservées "
                   "en session et dans la sauvegarde locale.")
        _dups = find_duplicates(df)
        st.markdown("#### Transactions potentiellement dupliquées")
        if _dups.empty:
            st.success("Aucun doublon potentiel détecté.")
        else:
            for _did, _group in _dups.groupby("detection_id"):
                _r = _group.iloc[0]
                _state = _decisions.get(_did, "à valider")
                st.write(f"**{_r['type_detection']}** · confiance {_r['confiance']} · "
                         f"{_r['counterparty']} · {fmt_eur(_r['amount'])} · "
                         f"{len(_group)} occurrence(s) · décision : {_state}")
                show(_group.drop(columns=["empreinte"], errors="ignore"))
                if not can(role, "validations"):
                    st.caption("Décision réservée aux rôles user et admin.")
                    continue
                _c1, _c2, _c3 = st.columns(3)
                if _c1.button("Confirmer le doublon", key=f"dup_ok_{_did}"):
                    require(role, "validations")
                    _decisions[_did] = "confirme"
                    audit("Doublon confirmé", str(_did))
                    st.rerun()
                if _c2.button("Rejeter (pas un doublon)", key=f"dup_no_{_did}"):
                    require(role, "validations")
                    _decisions[_did] = "rejete"
                    audit("Doublon rejeté", str(_did))
                    st.rerun()
                if _c3.button("Réinitialiser", key=f"dup_reset_{_did}"):
                    require(role, "validations")
                    _decisions.pop(_did, None)
                    st.rerun()
            st.caption("Un doublon confirmé reste affiché et comptabilisé : sa correction "
                       "se fait dans l'export bancaire source, jamais par suppression silencieuse ici.")
        st.markdown("#### Transferts internes probables")
        if _transfers_all.empty:
            st.success("Aucun transfert interne probable détecté (nécessite plusieurs comptes).")
        else:
            for _, _tr in _transfers_all.iterrows():
                _tid = _tr["detection_id"]
                _state = _decisions.get(_tid, "à valider")
                st.write(f"**{fmt_eur(_tr['montant'])}** · {_tr['compte_debit']} → {_tr['compte_credit']} · "
                         f"débit {pd.to_datetime(_tr['date_debit']).strftime('%d/%m/%Y')} · "
                         f"crédit {pd.to_datetime(_tr['date_credit']).strftime('%d/%m/%Y')} · "
                         f"confiance {_tr['confiance']} · décision : {_state}")
                if not can(role, "validations"):
                    st.caption("Décision réservée aux rôles user et admin.")
                    continue
                _c1, _c2, _c3 = st.columns(3)
                if _c1.button("Confirmer le transfert interne", key=f"trf_ok_{_tid}"):
                    require(role, "validations")
                    _decisions[_tid] = "confirme"
                    audit("Transfert interne confirmé", str(_tid))
                    st.rerun()
                if _c2.button("Rejeter (flux réel)", key=f"trf_no_{_tid}"):
                    require(role, "validations")
                    _decisions[_tid] = "rejete"
                    audit("Transfert interne rejeté", str(_tid))
                    st.rerun()
                if _c3.button("Réinitialiser", key=f"trf_reset_{_tid}"):
                    require(role, "validations")
                    _decisions.pop(_tid, None)
                    st.rerun()
            st.caption("Seuls les transferts confirmés sont exclus des encaissements/décaissements "
                       "consolidés ; réinitialiser ou rejeter les réintègre immédiatement.")

        if can(role, "export"):
            require(role, "export")
            buffer = io.BytesIO()
            safe_export_frame(filtered).to_excel(buffer, index=False)
            st.download_button("⬇️ Exporter la sélection (Excel)", buffer.getvalue(), "transactions_filtrees.xlsx")
        else:
            st.caption("Export réservé au rôle admin.")

# --- Onglet Clients et fournisseurs : répertoires et contrôle qualité ---
if tab_ops is not None:
    with tab_ops:
        st.subheader("Répertoire clients et fournisseurs")
        st.caption("Répertoires fictifs ou fichiers CSV/XLSX importés. Les modifications ne sont pas persistées : exportez les tableaux pour conserver un instantané local.")
        client_col, supplier_col = st.columns(2)
        with client_col:
            st.markdown("#### Clients")
            if clients is None or clients.empty:
                st.info("Importez un répertoire clients ou lancez la démonstration.")
            else:
                stats = directory_summary(clients)
                st.metric("Clients référencés", stats["total"])
                st.caption(f"Actifs : {stats['actifs']} · Emails invalides : {stats['emails_invalides']} · Doublons potentiels : {stats['doublons']}")
                st.dataframe(clients, width="stretch", hide_index=True)
                if can(role, "export"):
                    export_csv_download("Exporter les clients (CSV)", clients,
                                        "clients_export.csv", "export_clients")
                else:
                    st.caption("Export réservé au rôle admin.")
        with supplier_col:
            st.markdown("#### Fournisseurs")
            if suppliers is None or suppliers.empty:
                st.info("Importez un répertoire fournisseurs ou lancez la démonstration.")
            else:
                stats = directory_summary(suppliers)
                st.metric("Fournisseurs référencés", stats["total"])
                st.caption(f"Actifs : {stats['actifs']} · Emails invalides : {stats['emails_invalides']} · Doublons potentiels : {stats['doublons']}")
                st.dataframe(suppliers, width="stretch", hide_index=True)
                if can(role, "export"):
                    export_csv_download("Exporter les fournisseurs (CSV)", suppliers,
                                        "fournisseurs_export.csv", "export_fournisseurs")
                else:
                    st.caption("Export réservé au rôle admin.")
        st.divider()
        st.subheader("Contrôle des coûts par chantier")
        if chantier_costs is None or chantier_costs.empty:
            st.info("Importez un fichier de coûts chantier CSV/XLSX ou lancez la démonstration.")
        else:
            cost_report = chantier_cost_control(chantier_costs)
            invalid_costs = pd.DataFrame(cost_report.attrs.get("invalid_values", []))
            if not invalid_costs.empty:
                st.warning(f"{len(invalid_costs)} valeur(s) de coûts illisible(s), comptée(s) à 0 € : "
                           "les totaux sont potentiellement sous-estimés.")
                with st.expander("Voir les valeurs illisibles"):
                    st.dataframe(invalid_costs, width="stretch", hide_index=True)
            negative_costs = pd.DataFrame(cost_report.attrs.get("negative_values", []))
            if not negative_costs.empty:
                st.warning(f"{len(negative_costs)} montant(s) négatif(s) détecté(s) et neutralisé(s) à 0 € : vérifiez les lignes sources.")
                with st.expander("Voir les montants négatifs"):
                    st.dataframe(negative_costs, width="stretch", hide_index=True)
            market_issues = pd.DataFrame(cost_report.attrs.get("market_inconsistencies", []))
            if not market_issues.empty:
                st.warning("Plusieurs montants de marché différents existent pour un même chantier. Le calcul actuel retient le montant le plus élevé ; vérifiez les marchés et avenants.")
                with st.expander("Voir les marchés incohérents"):
                    st.dataframe(market_issues, width="stretch", hide_index=True)
            total_budget = float(cost_report["budget"].sum())
            total_committed = float(cost_report["engage"].sum())
            total_paid = float(cost_report["paye"].sum())
            c1, c2, c3 = st.columns(3)
            c1.metric("Budget total", f"{total_budget:,.0f} €".replace(",", " "))
            c2.metric("Engagé", f"{total_committed:,.0f} €".replace(",", " "), delta=f"{total_committed-total_budget:+,.0f} € vs budget".replace(",", " "), delta_color="inverse")
            c3.metric("Déjà payé", f"{total_paid:,.0f} €".replace(",", " "))
            st.dataframe(cost_report, width="stretch", hide_index=True)
            if can(role, "export"):
                export_csv_download("Exporter le contrôle des coûts (CSV)", cost_report,
                                    "controle_couts_chantiers.csv", "export_chantier_costs")
            else:
                st.caption("Export réservé au rôle admin.")


# --- Onglet Admin / Paramètres (admin uniquement, invisible sinon) ---
if tab_admin is not None:
    with tab_admin:
        render_admin()
