"""Dashboard intelligent de trésorerie pour PME.

Importez un export bancaire Excel ou CSV, ou lancez la démonstration
avec des données entièrement fictives.
"""
import io

import altair as alt
import pandas as pd
import streamlit as st

from core import (anomalies, by_category, forecast, kpis, load_rules,
                  monthly_cashflow, preprocess, recurring_charges, top_counterparties)

st.set_page_config(page_title="Dashboard Trésorerie PME", layout="wide")
st.title("💰 Dashboard de trésorerie PME")
st.caption(
    "Analysez vos flux bancaires : encaissements, décaissements, solde, "
    "catégories de charges et principales contreparties. "
    "Vos données restent dans votre session, rien n'est envoyé à un serveur tiers."
)

rules = load_rules()

with st.sidebar:
    st.header("📂 Données")
    uploaded = st.file_uploader("Export bancaire (.xlsx, .xls, .csv)", type=["xlsx", "xls", "csv"])
    demo = st.button("▶️ Lancer la démonstration (données fictives)", use_container_width=True)
    st.markdown(
        "**Colonnes attendues** : contrepartie, montant, date. "
        "Les exports Qonto et la plupart des banques sont reconnus automatiquement."
    )

df = None
if uploaded is not None:
    try:
        raw = pd.read_csv(uploaded, sep=None, engine="python") if uploaded.name.endswith(".csv") else pd.read_excel(uploaded)
        df = preprocess(raw, rules)
    except Exception as e:  # noqa: BLE001
        st.error(f"Erreur de lecture du fichier : {e}")
elif demo or st.session_state.get("demo"):
    st.session_state["demo"] = True
    df = preprocess(pd.read_csv("data/demo_transactions.csv"), rules)
    st.info("Démonstration avec des données 100 % fictives, générées pour l'exemple.")

if df is None:
    st.info("💡 Chargez votre export bancaire ou lancez la démonstration pour commencer.")
    st.stop()

with st.sidebar:
    st.header("🎛️ Filtres")
    min_date, max_date = df["date"].min().date(), df["date"].max().date()
    date_range = st.date_input("Période", [min_date, max_date], min_value=min_date, max_value=max_date)
    categories = st.multiselect("Catégories", sorted(df["category"].unique()), default=sorted(df["category"].unique()))

start, end = pd.to_datetime(date_range[0]), pd.to_datetime(date_range[1])
filtered = df[(df["date"] >= start) & (df["date"] <= end) & (df["category"].isin(categories))]
if filtered.empty:
    st.warning("Aucune transaction sur cette sélection.")
    st.stop()

k = kpis(filtered)
c1, c2, c3, c4 = st.columns(4)
c1.metric("Total encaissé", f"{k['received']:,.0f} €")
c2.metric("Total décaissé", f"{abs(k['spent']):,.0f} €")
c3.metric("Solde net de la période", f"{k['net']:,.0f} €")
c4.metric("Opérations", k["count"])

tab_flux, tab_cat, tab_top, tab_prev, tab_data = st.tabs(
    ["📈 Flux mensuels", "🧾 Catégories", "🏆 Contreparties", "🔮 Prévision et alertes", "📋 Transactions"]
)

with tab_flux:
    monthly = monthly_cashflow(filtered)
    long = monthly.melt(id_vars="month", value_vars=["encaissements", "decaissements"], var_name="flux", value_name="montant")
    bars = alt.Chart(long).mark_bar().encode(
        x=alt.X("month:T", title="Mois"), y=alt.Y("montant:Q", title="€"),
        color=alt.Color("flux:N", title=""), tooltip=["month:T", "flux:N", alt.Tooltip("montant:Q", format=",.0f")],
    )
    line = alt.Chart(monthly).mark_line(point=True, color="#111").encode(
        x="month:T", y=alt.Y("solde_cumule:Q", title="Solde cumulé (€)"),
        tooltip=["month:T", alt.Tooltip("solde_cumule:Q", format=",.0f")],
    )
    st.altair_chart((bars + line).properties(height=380), use_container_width=True)
    st.dataframe(monthly, use_container_width=True)

with tab_cat:
    cats = by_category(filtered)
    chart = alt.Chart(cats).mark_bar().encode(
        x=alt.X("abs_total:Q", title="Montant absolu (€)"),
        y=alt.Y("category:N", sort="-x", title=""),
        color=alt.condition(alt.datum.total > 0, alt.value("#2ca02c"), alt.value("#d62728")),
        tooltip=["category:N", alt.Tooltip("total:Q", format=",.0f"), "operations:Q"],
    )
    st.altair_chart(chart.properties(height=360), use_container_width=True)
    st.dataframe(cats.drop(columns="abs_total"), use_container_width=True)

with tab_top:
    st.dataframe(top_counterparties(filtered).drop(columns="abs_total"), use_container_width=True)

with tab_prev:
    st.subheader("Prévision de trésorerie")
    st.caption("Projection simple à partir du flux net moyen des 3 derniers mois de la sélection.")
    st.dataframe(forecast(filtered), use_container_width=True)
    st.subheader("Charges récurrentes")
    st.caption("Charges présentes sur au moins 3 mois, avec l'écart du dernier mois par rapport à la moyenne.")
    rec = recurring_charges(filtered)
    st.dataframe(rec, use_container_width=True) if not rec.empty else st.info("Aucune charge récurrente détectée.")
    st.subheader("Opérations inhabituelles")
    st.caption("Montants supérieurs à 3 fois la médiane de leur catégorie, à vérifier.")
    an = anomalies(filtered)
    st.dataframe(an, use_container_width=True) if not an.empty else st.success("Aucune opération inhabituelle détectée.")

with tab_data:
    st.dataframe(filtered.sort_values("date", ascending=False), use_container_width=True)
    buffer = io.BytesIO()
    filtered.to_excel(buffer, index=False)
    st.download_button("⬇️ Exporter la sélection (Excel)", buffer.getvalue(), "transactions_filtrees.xlsx")
