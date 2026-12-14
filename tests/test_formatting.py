import pandas as pd
from formatting import fmt_eur, format_frame

def test_fmt_eur_francais():
    assert fmt_eur(1234567) == "1\u202f234\u202f567 €"

def test_format_frame_identique_avant_apres_extraction():
    frame = pd.DataFrame({"date": pd.to_datetime(["2026-12-01"]),
                          "amount": [1234.5], "counterparty": ["Client A"]})
    out = format_frame(frame)
    assert list(out.columns) == ["Date", "Montant (€)", "Contrepartie"]
    assert out.iloc[0]["Date"] == "01/12/2026"
    assert out.iloc[0]["Montant (€)"] == "1 234,50"
