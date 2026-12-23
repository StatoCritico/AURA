"""Prev. incendi, albero dell'adeguamento: stati, unione fra strutture e attività 68, conteggi separati."""

from __future__ import annotations

import unittest
from datetime import date
from types import SimpleNamespace as N

from common.prevenzione_incendi import albero as A
from common.prevenzione_incendi import strategia as S
from common.prevenzione_incendi.adeguamento_calcoli import situazione

OGGI = date(2026, 12, 1)


def _sede(i, ambito=1, dismessa=False, tipo="edificio"):
    return N(id=i, codice=f"{ambito}S{i:02d}", denominazione=f"Sede {i}", ambito_id=ambito, dismessa=dismessa, tipo=tipo)


def _att(i, sede, numero, rinnovo=None, stato="attiva", pad=None, scia=None):
    return (N(id=i, sede_id=sede, padiglione_id=pad, stato=stato, descrizione=None, tipo_permesso="SCIA", data_scia=scia,
              data_rinnovo=None, prossimo_rinnovo=rinnovo, numero=numero, valido_al=None),
            N(numero=numero, codice=f"{numero}.1.A", categoria="A", descrizione="Prova", rinnovo_anni=5))  # fmt: skip


def _str(i, sede, stato, tipologia=S.OSPEDALE, pad=None, scadenza=None, step=3, ordine=None):
    return N(id=i, sede_id=sede, padiglione_id=pad, denominazione=f"Struttura {i}", tipologia=tipologia, stato=stato,
             step_raggiunto=step, percentuale=None, prossima_scadenza=scadenza, ordine=ordine, data_scia_finale=None,
             percorso="Per punti", superficie_mq=None, posti_letto=None)  # fmt: skip


def _albero(sedi, attivita=(), strutture=(), scadenze=(), **k):
    return A.costruisci(ambiti=[N(id=2, numero=2, nome="Sud"), N(id=1, numero=1, nome="Nord")], sedi=sedi,
                        padiglioni=[N(id=5, codice="1S01A", nome="Blocco A")], attivita=attivita, strutture=strutture,
                        valuta=lambda r: situazione(r, attivita=[a for a, _ in attivita], scadenze_legge=scadenze, oggi=OGGI),
                        oggi=OGGI, **k)  # fmt: skip


class Albero(unittest.TestCase):
    def test_tutti_gli_stati_dichiarati_hanno_il_loro(self):
        self.assertEqual(set(A.DA_DICHIARATO), set(S.STATI))

    def test_stato_dalla_scadenza(self):
        for d, atteso in ((date(2026, 11, 30), "scaduta"), (OGGI, "in_scadenza"), (date(2027, 5, 30), "in_scadenza"),
                          (date(2027, 5, 31), "in_regola"), (None, "senza_data")):  # fmt: skip
            self.assertEqual(A.stato_scadenza(d, OGGI, 180), atteso, d)

    def test_attivita_cessate_in_progetto_e_scadenza_calcolata(self):
        d = _albero([_sede(1)], [_att(1, 1, 74, stato="cessata"), _att(2, 1, 49, date(2020, 1, 1), "in progetto"),
                                 _att(3, 1, 34, scia=date(2020, 1, 1))])  # fmt: skip
        nodi = {a["id"]: a for a in d["ambiti"][0]["sedi"][0]["attivita"]}
        self.assertEqual({k: v["stato"] for k, v in nodi.items()}, {2: "in_progetto", 3: "scaduta"})
        self.assertEqual(nodi[3]["prossimo_rinnovo"], "2025-01-01")

    def test_struttura_e_attivita_68_contate_una_volta(self):
        d = _albero([_sede(1)], [_att(1, 1, 68, date(2030, 1, 1)), _att(2, 1, 74, date(2026, 1, 1))],
                    [_str(1, 1, "Lavori in corso")])  # fmt: skip
        sede = d["ambiti"][0]["sedi"][0]
        self.assertEqual(sede["strutture"][0]["attivita"]["id"], 1)
        self.assertEqual([a["id"] for a in sede["attivita"]], [2])
        self.assertEqual(d["totali"], {"sedi": 1, "sanitarie": {"totale": 1, "stati": {"in_adeguamento": 1}},
                                       "altre": {"totale": 1, "stati": {"scaduta": 1}}})  # fmt: skip
        self.assertFalse(sede["strutture"][0]["attivita_68_mancante"])
        self.assertEqual((sede["stato"], d["ambiti"][0]["stato"]), ("scaduta", "scaduta"))

    def test_attivita_68_nella_struttura_dello_stesso_padiglione(self):
        d = _albero([_sede(1)], [_att(1, 1, 68, date(2030, 1, 1), pad=5)],
                    [_str(1, 1, "Adeguata", ordine=1), _str(2, 1, "Adeguata", pad=5, ordine=2)])
        s = d["ambiti"][0]["sedi"][0]["strutture"]
        self.assertEqual([(x["attivita"] or {}).get("id") for x in s], [None, 1])
        self.assertEqual([x["attivita_68_mancante"] for x in s], [False, False])  # la sede ce l'ha

    def test_attivita_68_non_censita(self):
        d = _albero([_sede(1)], strutture=[_str(1, 1, "Allineata"), _str(2, 1, "Allineata", S.ALTRA), _str(3, 1, "Non soggetta")])
        s = {x["id"]: x["attivita_68_mancante"] for x in d["ambiti"][0]["sedi"][0]["strutture"]}
        self.assertEqual(s, {1: True, 2: False, 3: False})
        self.assertEqual(d["totali"]["sanitarie"]["totale"], 3)

    def test_permesso_scaduto_peggiora_la_struttura_ma_non_il_dichiarato(self):
        d = _albero([_sede(1), _sede(2)], [_att(1, 1, 68, date(2026, 1, 1)), _att(2, 2, 68)],
                    [_str(1, 1, "Adeguata"), _str(2, 2, "Adeguata", scadenza=date(2027, 1, 1))])
        a, b = (x["strutture"][0] for x in d["ambiti"][0]["sedi"])
        self.assertEqual((a["stato"], a["stato_dichiarato"], a["prossimo_rinnovo"]), ("scaduta", "Adeguata", "2026-01-01"))
        self.assertEqual((b["stato"], b["prossimo_rinnovo"]), ("in_scadenza", "2027-01-01"))  # data della struttura

    def test_scadenze_di_legge_e_avvisi(self):
        def legge(step, giorno):
            return N(tipologia=S.OSPEDALE, percorso="Tutti", step=step, requisito=f"Step {step}", percentuale=None,
                     scadenza=giorno, scadenza_precedente=None, norma=None, da_verificare=False, valido_al=None)  # fmt: skip

        leggi = [legge(2, date(2023, 4, 24)), legge(3, date(2027, 4, 24))]
        d = _albero([_sede(1)], strutture=[_str(1, 1, "Allineata", step=1)], scadenze=leggi)
        s = d["ambiti"][0]["sedi"][0]["strutture"][0]
        self.assertEqual(s["prossima_legge"], {"step": 3, "scadenza": "2027-04-24", "requisito": "Step 3"})
        self.assertEqual(s["scaduta_legge"]["step"], 2)
        self.assertEqual(len(s["avvisi"]), 1)
        self.assertEqual(s["stato"], "in_regola")  # dichiarato dall'ufficio: AURA avvisa, non lo cambia

    def test_sedi_vuote_solo_se_richieste(self):
        sedi = [_sede(1), _sede(2), _sede(3, dismessa=True), _sede(4, tipo="terreno"), _sede(5, ambito=2)]
        att = [_att(1, 1, 74)]
        self.assertEqual([s["id"] for a in _albero(sedi, att)["ambiti"] for s in a["sedi"]], [1])
        d = _albero(sedi, att, tutte=True)
        self.assertEqual([(a["numero"], [s["id"] for s in a["sedi"]]) for a in d["ambiti"]], [(1, [1, 2]), (2, [5])])
        self.assertIsNone(d["ambiti"][1]["stato"])


if __name__ == "__main__":
    unittest.main()
