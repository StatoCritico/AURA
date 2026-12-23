"""Dati già noti ad AURA nelle domande e nei campi di un atto nuovo (23/12/2026). Dati inventati.
    python -m unittest common.tests.test_precompilazione
"""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from common.contratti import precompilazione as PC

CONTRATTO = {
    "codice": "AQ03CA04", "categoria": "L", "titolo": "Lavori di prova", "cig": "B123456789", "cup": None, "importo": Decimal("95000.00"),
    "importo_sicurezza": Decimal("5000"), "importo_opzioni": Decimal("10000"), "iva_percentuale": Decimal("22.00"),
    "determina_numero": "12", "determina_data": date(2026, 12, 1), "dec_nome": "Ing. Carla Esempio", "finanziamento_dettaglio": "PNRR M6",
}  # fmt: skip
OPERATORE = {"denominazione": "Edilizia Esempio S.r.l.", "tipo": "impresa", "partita_iva": "01234567890", "pec": "e@pec.example.it"}


def dati(**altri):
    return PC.Dati(**{"contratto": CONTRATTO, "famiglia": "contratto_applicativo", "codice_appalti": "D.Lgs. 36/2023 (…)",
                      "operatore": OPERATORE, "accordo_quadro": {"titolo": "Accordo di prova", "cig": "A000000000"},
                      "modulo_rup": {"importo_base": Decimal("100000"), "oneri_inclusi": True, "sicurezza": "psc_schema_tipo"},
                      "unita_nome": "U.O. Attività Tecniche di Prova", "unita_direttore": "Ing. Dina Capo"} | altri)  # fmt: skip


class Precompilazione(unittest.TestCase):
    def compila(self, campi, domande=(), risposte=None, valori=None, altri=(), d=None):
        definizione = {"campi": {k: {"tipo": t} for k, t in campi.items()}, "domande": list(domande)}
        return PC.compila(definizione, d or dati(), risposte or {}, valori or {}, altri)

    def test_campi_con_il_formato_della_casella(self):
        _, v = self.compila({"importo_contratto": "importo", "determina_data": "data", "aliquota_iva": "numero", "numero_ca": "testo",
                             "operatore_piva": "codice_fiscale_piva", "aq_oggetto": "testo_lungo", "direttore_uo": "testo",
                             "importo_lavori_ribasso": "importo", "cup": "cup", "allegati": "elenco", "altro": "testo"})  # fmt: skip
        self.assertEqual(v, {"importo_contratto": "95.000,00", "determina_data": "2026-12-01", "aliquota_iva": "22", "numero_ca": "4",
                             "operatore_piva": "01234567890", "aq_oggetto": "Accordo di prova", "direttore_uo": "Ing. Dina Capo",
                             "importo_lavori_ribasso": "95.000,00"})  # fmt: skip
        # la data in un campo di testo si legge all'italiana
        self.assertEqual(self.compila({"determina_data": "testo"})[1], {"determina_data": "01/12/2026"})

    def test_domande_solo_se_il_dato_lo_dimostra(self):
        si_no = lambda i: {"id": i, "tipo": "si_no"}  # noqa: E731
        r, _ = self.compila({}, [
            {"id": "categoria", "tipo": "scelta", "opzioni": {"lavori": "Lavori", "servizi": "Servizi"}},
            {"id": "codice_applicabile", "tipo": "scelta", "opzioni": {"dlgs_36": "", "dlgs_50": ""}},
            {"id": "unita_operativa", "tipo": "scelta", "opzioni": {"a": "U.O. Altra", "p": "Attività tecniche di prova"}},
            {"id": "sicurezza", "tipo": "scelta", "opzioni": {"psc_tipo": "PSC schema tipo"}},
            {"id": "importo_soglia", "tipo": "importo"}, {"id": "aq_oggetto", "tipo": "testo"},
            si_no("contratto_applicativo"), si_no("professionista"), si_no("pnrr"), si_no("ha_cup"), si_no("conflitto_assente"),
            si_no("durc_regolare"), si_no("rti"),
        ])  # fmt: skip
        # niente CUP: la domanda resta aperta; requisiti, DURC e conflitti non si rispondono mai da soli
        self.assertEqual(r, {"categoria": "lavori", "codice_applicabile": "dlgs_36", "unita_operativa": "p", "sicurezza": "psc_tipo",
                             "importo_soglia": "105.000,00", "aq_oggetto": "Accordo di prova", "contratto_applicativo": True,
                             "professionista": False, "pnrr": True})  # fmt: skip

    def test_non_sovrascrive_e_prende_il_resto_dagli_altri_atti(self):
        altri = [({"rti": True}, {"legale_rappresentante": "Ugo Prova", "numero_sal": "3", "determina_numero": "99", "repertorio": ""}),
                 ({}, {"legale_rappresentante": "Vecchio Nome", "repertorio": "123/2026", "dichiarante_codice_fiscale": "X"})]  # fmt: skip
        r, v = self.compila({k: "testo" for k in ("legale_rappresentante", "numero_sal", "determina_numero", "repertorio", "cig",
                                                 "dichiarante_codice_fiscale")}, [{"id": "rti", "tipo": "si_no"}],
                            valori={"cig": "SCRITTO"}, altri=altri)  # fmt: skip
        self.assertEqual(v, {"legale_rappresentante": "Ugo Prova", "determina_numero": "12", "repertorio": "123/2026", "cig": "SCRITTO"})
        self.assertEqual(r, {"rti": True})

    def test_subappalto_senza_gli_importi_del_contratto(self):
        _, v = self.compila({"subappaltatore": "testo", "oneri_sicurezza": "importo", "importo_contratto": "importo"})
        self.assertEqual(v, {"importo_contratto": "95.000,00"})


if __name__ == "__main__":
    unittest.main()
