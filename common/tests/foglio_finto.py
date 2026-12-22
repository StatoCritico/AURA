"""Modello Excel di prova: un conto con ribasso, percentuali, date, elenco e formula nel testo."""

from __future__ import annotations

import base64
import io

CODICE = "AURA_PROVA_FOGLIO"


def xlsx() -> bytes:
    import openpyxl

    libro = openpyxl.Workbook()
    f = libro.active
    f.title = "Conto"
    f["A1"] = "Oggetto"
    f["A2"] = "Totale"
    f["B2"] = 0
    f["B2"].number_format = "#,##0.00"
    f["B3"].number_format = "0.000%"
    f["B4"] = "=B2*(1-B3)"
    f["B4"].number_format = "#,##0.00"
    f["B5"] = '="Netto euro "&FIXED(B4,2)'
    f["B6"].number_format = "dd/mm/yyyy"
    f["B9"] = "=SUM(B10:B12)"
    libro.create_sheet("Altro foglio")["A1"] = "resta com'è"
    uscita = io.BytesIO()
    libro.save(uscita)
    return uscita.getvalue()


def modello(**cambia) -> dict:
    def cap(i, testo, **k):
        return {"id": i, "testo": testo, **k}

    d = {
        "codice": CODICE, "titolo": "Conto di prova", "tipologia_atto": "CERTIFICATO", "provvedimento": "Certificato",
        "organo": "RUP", "formula_dispositivo": "CERTIFICA",
        "domande": [{"id": "ha_ribasso", "testo": "C'è un ribasso?", "tipo": "si_no"}],
        "campi": {
            "oggetto_contratto": {"etichetta": "Oggetto", "tipo": "testo_lungo"},
            "operatore_denominazione": {"etichetta": "Appaltatore"},
            "totale": {"etichetta": "Totale", "tipo": "importo"},
            "ribasso": {"etichetta": "Ribasso", "tipo": "percentuale"},
            "data_adozione": {"etichetta": "Data", "tipo": "data"},
            "acconti": {"etichetta": "Acconti", "tipo": "elenco", "obbligatorio": False,
                        "sottocampi": {"data": {"etichetta": "Data", "tipo": "data"},
                                       "importo": {"etichetta": "Importo", "tipo": "importo"}}},
        },
        "fasi": [
            {"numero": 1, "titolo": "Dati", "sezioni": [{"titolo": "Oggetto", "oggetto": True, "capoversi": [
                cap("oggetto", "Conto: {{oggetto_contratto}}, {{operatore_denominazione}}")]}]},
            {"numero": 2, "titolo": "Importi", "sezioni": [{"titolo": "Importi", "capoversi": [
                cap("totale", "Totale {{totale}}"), cap("ribasso", "Ribasso {{ribasso}}%", se="ha_ribasso"),
                cap("acconti", "{{acconti.data}}: {{acconti.importo}}", ripeti_per="acconti")]}]},
            {"numero": 3, "titolo": "Esito", "sezioni": [{"titolo": "Esito", "capoversi": [cap("esito", "Si certifica.")]}]},
            {"numero": 4, "titolo": "Data", "sezioni": [{"titolo": "Data", "capoversi": [cap("data", "{{data_adozione}}")]}]},
        ],
        "foglio": {
            "contenuto": base64.b64encode(xlsx()).decode(),
            "celle": {
                "B1": "{{oggetto_contratto}}", "B2": "={{totale}}+0",
                "B3": [{"se": "ha_ribasso", "valore": "{{ribasso}}"}, {"valore": "=0"}],
                "B6": "{{data_adozione}}", "Altro foglio!C7": "Data: {{data_adozione}}",
            },
            "elenchi": [{"campo": "acconti", "riga": 10, "massimo": 3, "colonne": {"A": "data", "B": "importo"}}],
        },
    }  # fmt: skip
    return {**d, **cambia}
