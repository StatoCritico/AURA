"""Nome e riconoscimento degli ordini di lavoro (common/contratti/odl.py, decisioni del 19/12/2026)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from common.contratti import odl  # noqa: E402


@pytest.mark.parametrize("scritto, atteso", [
    ("AQ03CA04", "AQ03CA04"), ("aq3ca4", "AQ03CA04"), ("AQ3 CA4", "AQ03CA04"), ("AQ03-CA04", "AQ03CA04"),
    ("AQ3", "AQ03"), ("26l5", "26L05"), ("26L05", "26L05"), ("25L105", "25L105"), ("gs4", "GS04"),
    ("27G1", "27G01"), ("CA04", None), ("pippo", None), ("", None), (None, None),
])  # fmt: skip
def test_normalizza_codice(scritto, atteso):
    assert odl.normalizza_codice(scritto) == atteso


def test_nome_e_cartella():
    assert odl.nome_odl("AQ03CA04", 2) == "AQ03CA04 OdL 02"
    assert odl.nome_odl("aq3ca4", 2) == "AQ03CA04 OdL 02"
    assert odl.nome_odl("26L05", 1) == "26L05 OdL 01"
    assert odl.nome_odl(None, 7) == "OdL 07"
    assert odl.nome_odl("26L05", 120) == "26L05 OdL 120"
    assert odl.cartella_odl(2) == "OdL 02"
    for nome, n in (("OdL 02", 2), ("OdL2", 2), ("odl_02 caldaia", 2), ("O.d.L. n. 3", 3), ("OdL 00", None),
                    ("Odlxx", None), ("SAL 2", None), (None, None)):  # fmt: skip
        assert odl.numero_da_cartella(nome) == n, nome


@pytest.mark.parametrize("scritto", [
    "AQ03CA04 OdL 02", "AQ3CA4 OdL 2", "AQ03CA04-OdL02", "AQ03CA04OdL02", "aq03ca04 odl 02", "AQ03CA04_OdL_2",
    "AQ03 OdL 4.02", "AQ3 OdL 4.2", "AQ03CA04 ordine di lavoro n. 2", "AQ03CA04 O.d.L. 2",
])  # fmt: skip
def test_varianti_dello_stesso_odl(scritto):
    r = odl.riconosci_odl(scritto)
    assert r is not None and r.identificato, scritto
    assert (r.codice, r.numero, r.nome) == ("AQ03CA04", 2, "AQ03CA04 OdL 02")
    assert odl.stesso_odl(scritto, "AQ03CA04 OdL 02")


@pytest.mark.parametrize("scritto", ["OdL 4.02", "04.02", "4.2", "OdL 04.02", "CA4 OdL 2", "CA04-OdL02", "OdL n. 4.2"])
def test_ca_punto_odl_nel_contesto_dell_aq(scritto):
    assert odl.riconosci_odl(scritto, contesto="AQ03").nome == "AQ03CA04 OdL 02"
    # dentro un altro applicativo dello stesso AQ: vale il CA scritto
    assert odl.riconosci_odl(scritto, contesto="AQ03CA07").nome == "AQ03CA04 OdL 02"
    # in un altro accordo quadro è un altro OdL
    assert odl.riconosci_odl(scritto, contesto="AQ05").nome == "AQ05CA04 OdL 02"


def test_odl_da_solo_nel_contratto_aperto():
    assert odl.riconosci_odl("OdL 02", contesto="26L05").nome == "26L05 OdL 01".replace("01", "02")
    assert odl.riconosci_odl("2", contesto="26l5").nome == "26L05 OdL 02"
    assert odl.riconosci_odl("OdL 2", contesto="AQ03CA04").nome == "AQ03CA04 OdL 02"
    # nell'accordo quadro manca il CA
    r = odl.riconosci_odl("OdL 2", contesto="AQ03")
    assert not r.identificato and "contratto applicativo" in r.motivo
    # senza contesto
    r = odl.riconosci_odl("OdL 2")
    assert not r.identificato and r.motivo


def test_ambiguo_non_si_indovina():
    noti = ["AQ03CA04", "AQ05CA04", "AQ05CA01", "26L05"]
    r = odl.riconosci_odl("OdL 4.02", contratti=noti)
    assert not r.identificato and r.ambiguo
    assert r.candidati == ["AQ03CA04", "AQ05CA04"] and "più accordi quadro" in r.motivo
    assert r.nome is None
    # un solo AQ con il CA01: si identifica
    assert odl.riconosci_odl("1.3", contratti=noti).nome == "AQ05CA01 OdL 03"
    r = odl.riconosci_odl("9.1", contratti=noti)
    assert not r.identificato and not r.ambiguo and "CA09" in r.motivo
    assert odl.chiave_odl("OdL 4.02", contratti=noti) is None


def test_accordo_quadro_senza_ca():
    r = odl.riconosci_odl("AQ03 OdL 2")
    assert not r.identificato and "AQ03" in r.motivo


def test_non_sono_odl():
    for testo in ("", None, "2026", "SAL 2", "caldaia", "26L05", "1.2.3"):
        assert odl.interpreta_odl(testo) is None, testo
    assert odl.interpreta_odl("0") is None


def test_trova_nel_testo_libero():
    testo = ("Ordine AQ3CA4-OdL2 del 3.2.2025 per la caldaia; vedi anche l'OdL 4.03 e 26L05_OdL01, "
             "importo 4.02 euro, ordine di lavoro n. 7.")
    trovati = odl.trova_odl(testo)
    assert [(r.contratto, r.ca, r.numero) for r in trovati] == [
        ("AQ03CA04", None, 2), (None, 4, 3), ("26L05", None, 1), (None, None, 7)]
    assert trovati[0].testo == "AQ3CA4-OdL2"
    assert testo[trovati[0].inizio:trovati[0].fine] == "AQ3CA4-OdL2"
    # nel testo libero un numero senza la parola OdL non è un OdL; una data dopo OdL nemmeno
    assert odl.trova_odl("SAL n. 4.02 del 2025") == []
    assert odl.trova_odl("OdL 1.2.2025") == []
    # la parola dentro un'altra parola non conta
    assert odl.trova_odl("ModL 2") == []


def test_risoluzione_come_dict():
    d = odl.riconosci_odl("OdL 4.2", contesto="AQ03").come_dict()
    assert d == {"codice": "AQ03CA04", "numero": 2, "nome": "AQ03CA04 OdL 02", "identificato": True,
                 "ambiguo": False, "candidati": [], "motivo": None}  # fmt: skip


# --- contabilità per OdL (common/contratti/contabilita_odl.py) ---------------------------------

from datetime import date  # noqa: E402
from decimal import Decimal  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from common.contratti import contabilita_odl as codl  # noqa: E402


def test_contabilita_propria_tranne_applicativi():
    for macro in ("affidamento", "gara", "global", "servizio_professionale"):
        assert codl.contabilita_per_odl(macro), macro
    for macro in ("contratto_applicativo", "accordo_quadro", None):
        assert not codl.contabilita_per_odl(macro), macro
    assert codl.sottocartella_contabile(2) == "OdL 02"


def test_servizi_professionali_senza_odl():
    """«I servizi professionali non hanno gli OdL, hanno i ruoli» (utente, 19/12/2026 00:45)."""
    from common.contratti import ha_ordini, schede_annidate

    assert not ha_ordini("servizio_professionale", "I")
    assert not ha_ordini("gara", "E") and not ha_ordini("global", "I")
    assert not ha_ordini("accordo_quadro", "L")
    for macro in ("affidamento", "contratto_applicativo", "gara", "global"):
        assert ha_ordini(macro, "L"), macro
    assert schede_annidate("servizio_professionale", "I") == ("ruoli_mappati",)
    assert schede_annidate("gara", "E") == ("ruoli_mappati",)
    assert "ordini_lavoro" in schede_annidate("affidamento", "L")


@pytest.mark.parametrize("valore, atteso", [
    ("12.345,67", Decimal("12345.67")), ("12345.67", Decimal("12345.67")), ("€ 1.000", Decimal("1000")),
    ("1.234.567", Decimal("1234567")), (1500, Decimal("1500")), (2.5, Decimal("2.5")), ("", None), (None, None),
    ("n.d.", None), (True, None),
])  # fmt: skip
def test_importo(valore, atteso):
    assert codl.importo(valore) == atteso


def test_numerazione_e_importi():
    atti = [codl.valori_atto({"importo_pagamento": "5.000,00"}, {"numero_sal": "1", "numero_certificato": "1",
                                                                "importo_progressivo": "6.000,00"}),
            codl.valori_atto({"importo_pagamento": 3000}, {"numero_sal": "2", "importo_progressivo": "9000"}),
            {"numero_sal": "x"}]  # fmt: skip
    assert codl.prossimi_numeri(atti) == {"numero_sal": 3, "numero_certificato": 2}
    assert codl.prossimi_numeri([]) == {"numero_sal": 1, "numero_certificato": 1}
    assert codl.importi("20000", atti) == {"atti_contabili": 3, "contabilizzato": 9000.0, "liquidato": 8000.0,
                                            "residuo_contabile": 11000.0}  # fmt: skip
    assert codl.importi(None, [])["residuo_contabile"] is None


def test_segnaposto():
    o = SimpleNamespace(numero=2, oggetto="Bruciatore", progetto=None, importo=Decimal("12345.6"), data_avvio=date(2026, 2, 1),
                        data_fine=None, cup="J99", capitolo="")  # fmt: skip
    v = codl.segnaposto(o, "aq3ca4", contabilita_propria=True)
    assert v == {"odl_nome": "AQ03CA04 OdL 02", "odl_numero": "02", "odl_oggetto": "Bruciatore", "odl_importo": "12.345,60",
                 "odl_data_avvio": "01/02/2026", "odl_cup": "J99", "odl_cartella": "OdL 02"}  # fmt: skip
    assert "odl_cartella" not in codl.segnaposto(o, "AQ03CA04", contabilita_propria=False)
    assert set(v) <= set(codl.SEGNAPOSTO_ODL)


def test_cronologia_file_nelle_cartelle_degli_odl(tmp_path):
    from common.contratti.cronologia import documenti_cartella

    (tmp_path / "49_Contab" / "OdL 02").mkdir(parents=True)
    (tmp_path / "49_Contab" / "OdL 02" / "2026-03-01 SAL 1.pdf").write_bytes(b"x")
    (tmp_path / "49_Contab" / "2026-03-02 Fattura.pdf").write_bytes(b"x")
    candidati, _ = documenti_cartella(tmp_path)
    assert sorted(c.descrizione for c in candidati) == ["2026-03-02 Fattura", "OdL 02: 2026-03-01 SAL 1"]
