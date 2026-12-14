"""Régression : clés de widgets uniques dans l'onglet Impayés.

Bug production (après fusion PR n°10) : StreamlitDuplicateElementKey sur le
bouton « Affecter » quand plusieurs candidats d'une même facture partageaient
la même clé (transaction_id absent ou identique). Les clés doivent être
uniques par facture + candidat + transaction + occurrence.
"""
from formatting import widget_key


# Plusieurs candidats d'une même facture, sans identifiant de transaction :
# aucune clé dupliquée, pour Affecter comme pour Rejeter.
def test_candidats_meme_facture_sans_transaction_id():
    candidats = [
        {"date": "2026-01-20", "montant": 1000.0, "contrepartie": "Client Alpha"},
        {"date": "2026-02-04", "montant": 2000.0, "contrepartie": "Client Alpha"},
        {"date": "2026-03-05", "montant": 3000.0, "contrepartie": "Client Alpha"},
    ]
    for prefix in ("aff", "rej"):
        keys = [f"{prefix}-{widget_key('', 0, 'facture:alpha|ref:f-1', c, i)}"
                for i, c in enumerate(candidats)]
        assert len(set(keys)) == len(keys)


# Candidats strictement identiques (même transaction) : l'occurrence distingue.
def test_candidats_strictement_identiques():
    cand = {"date": "2026-01-20", "montant": 1000.0,
            "contrepartie": "Client Alpha", "transaction_id": "tx:compte a|ref-1"}
    keys = [widget_key("", 0, "facture:alpha|ref:f-1", cand, i) for i in range(3)]
    assert len(set(keys)) == 3


# Même candidat proposé pour deux factures, et paiements à désaffecter
# identiques sur une même facture : clés distinctes dans les deux cas.
def test_meme_transaction_plusieurs_factures_et_paiements():
    cand = {"date": "2026-01-20", "montant": 1000.0,
            "contrepartie": "Client Alpha", "transaction_id": "tx:compte a|ref-1"}
    keys = [widget_key("", row, f"facture:alpha|ref:f-{row}", cand, 0)
            for row in range(2)]
    assert len(set(keys)) == 2
    des = [f"des-{widget_key('', 0, 'facture:alpha|ref:f-1', cand, i)}"
           for i in range(2)]
    assert len(set(des)) == 2


# Rendu réel Streamlit (AppTest) : plusieurs candidats identiques d'une même
# facture, boutons Affecter/Rejeter/Désaffecter sans DuplicateElementKey.
def test_rendu_apptest_plusieurs_candidats_meme_facture():
    from streamlit.testing.v1 import AppTest
    code = (
        "import streamlit as st\n"
        "from formatting import widget_key\n"
        "cands = [{'date': '2026-01-20', 'montant': 1000.0,"
        " 'contrepartie': 'Client Alpha'}] * 3\n"
        "for i, c in enumerate(cands):\n"
        "    k = widget_key('', 0, 'facture:alpha|ref:f-1', c, i)\n"
        "    st.button('Affecter', key=f'aff-{k}')\n"
        "    st.button('Rejeter', key=f'rej-{k}')\n"
        "    st.button('Desaffecter', key=f'des-{k}')\n"
    )
    at = AppTest.from_string(code).run()
    assert not at.exception
    assert len(at.button) == 9
