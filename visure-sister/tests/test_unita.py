# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AUSL della Romagna – AURA
import pytest

from src import flussi, portale
from src.sessioni import ErroreSessione, stato_pagina, valida_comando


def test_stato_pagina_sister_e_personale():
    assert stato_pagina("https://sister3.agenziaentrate.gov.it/Servizi/", "Consultazioni e certificazioni", "sister") == "pronta"
    assert stato_pagina("https://portale.agenziaentrate.gov.it/PortaleWeb/home", "Area riservata", "sister") == "altro"
    assert stato_pagina("https://portale.agenziaentrate.gov.it/PortaleWeb/home", "", "personale") == "pronta"
    assert stato_pagina("https://telematici.agenziaentrate.gov.it/territorio/consultazioni/Avviso.do", "", "personale") == "pronta"
    assert stato_pagina("https://iampe.agenziaentrate.gov.it/sam/UI/Login?realm=/agenziaentrate", "Accedi", "personale") == "uscita"
    assert stato_pagina("https://sister3.agenziaentrate.gov.it/x/error_locked.jsp", "", "sister") == "in_sessione"
    assert stato_pagina("https://sister3.agenziaentrate.gov.it/Servizi/", "Sessione scaduta", "sister") == "scaduta"


def test_valida_comando_non_ripete_i_valori():
    assert valida_comando({"tipo": "clic", "x": 10, "y": 20}).x == 10
    assert valida_comando({"tipo": "testo", "testo": "abc"}).testo == "abc"
    assert valida_comando({"tipo": "tasto", "tasto": "Enter"}).tasto == "Enter"
    for corpo in (
        {"tipo": "tasto", "tasto": "SEGRETO-TASTO"},
        {"tipo": "clic", "x": "SEGRETO-X", "y": 1},
        {"tipo": "testo", "testo": "S" * 600},
        {"tipo": "SEGRETO-TIPO"},
        {"tipo": "clic", "x": 5000, "y": 1},
    ):
        with pytest.raises(ErroreSessione) as e:
            valida_comando(corpo)
        assert "SEGRETO" not in e.value.messaggio and e.value.codice == 422
    assert "SEGRETO" not in repr(valida_comando({"tipo": "testo", "testo": "SEGRETO"}))


def test_migliore_opzione_e_belfiore():
    prov = [("RA", "RAVENNA Territorio"), ("FC", "FORLI' Territorio"), ("RN", "RIMINI Territorio")]
    assert flussi.migliore_opzione(prov, "Ravenna") == "RA"
    assert flussi.migliore_opzione(prov, "Forlì-Cesena") == "FC"  # alias catastale
    assert flussi.migliore_opzione(prov, "Forli") == "FC"
    comuni = [("H199#RAVENNA#0#0", "RAVENNA"), ("C553#CERVIA#0#0", "CERVIA")]
    assert flussi.opzione_per_belfiore(comuni, "c553") == "C553#CERVIA#0#0"
    assert flussi.opzione_per_belfiore(comuni, "Z999") is None


def test_immobile_da_onclick():
    imm = flussi.immobile_da_onclick('setHiddenFields("100001#100001#F#12#345#H199##1# #RAVENNA","F")')
    assert imm["catasto"] == "F" and imm["foglio"] == "12" and imm["particella"] == "345"
    assert imm["belfiore"] == "H199" and imm["sezione"] is None and imm["subalterno"] == "1"
    assert imm["comune"] == "RAVENNA"
    assert flussi.immobile_da_onclick("altro()") is None


def test_trova_riga():
    righe = [{"foglio": "12", "particella": "345", "subalterno": "6"}, {"foglio": "12", "particella": "345", "subalterno": "7"}]
    assert flussi.trova_riga(righe, {"foglio": "12", "particella": "0345", "subalterno": "7"})[0] == 1
    i, nota = flussi.trova_riga(righe, {"foglio": "12", "particella": "345"})
    assert i == 0 and "2 immobili" in nota
    assert flussi.trova_riga(righe, {"foglio": "13", "particella": "345"})[0] is None


def test_tipo_file():
    assert flussi.tipo_file(b"%PDF-1.4", None, None) == ("pdf", "application/pdf")
    assert flussi.tipo_file(b"<?xml version='1.0'?><a/>", None, None)[0] == "xml"
    assert flussi.tipo_file(b"PK\x03\x04...", None, None)[0] == "zip"
    assert flussi.tipo_file(b"MAPPA\nBORDO", "estratto.CXF", None)[0] == "cxf"
    with pytest.raises(flussi.ErroreFlusso):
        flussi.tipo_file(b"<!DOCTYPE html><html>", None, None)


def test_ricette_personale_non_disponibili():
    for doc in ("attuale_xml", "storica_xml", "elaborato", "mappa_vettoriale"):
        with pytest.raises(flussi.NonDisponibile):
            flussi.ricetta("personale", doc, "F")
    with pytest.raises(flussi.NonDisponibile):
        flussi.ricetta("personale", "planimetria", "T")
    with pytest.raises(flussi.NonDisponibile):
        flussi.ricetta("personale", "mappa", "F")
    assert set(portale.RICETTE["sister"]) == set(portale.DOCUMENTI) == set(portale.RICETTE["personale"])


def test_portale_segna_da_verificare():
    """Ogni valore non confermato dalla ricognizione porta il commento DA VERIFICARE."""
    import inspect

    for riga in inspect.getsource(portale).splitlines():
        r = riga.strip()
        if (r.startswith(("URL_", "SEL_", "TESTO", "TESTI_", "PRONTA_", "VALORE_", "RE_"))) and "=" in r:
            assert "DA VERIFICARE" in r or "visto il 19/12/2026" in r or "visto il 20/12/2026" in r or "visto il 21/12/2026" in r or r.split("=")[1].strip().startswith(("URL_", "(")) or "basta l'indirizzo" in r, r
