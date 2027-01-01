"""Materiali, CAM e sicurezza di cantiere: regole pure e scadenze (common/esecuzione).

    python -m unittest common.tests.test_esecuzione_materiali_sicurezza
"""

from __future__ import annotations

import unittest
from datetime import date, timedelta
from types import SimpleNamespace as N

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from common.dati_ente import prova
from common.esecuzione import documentazione as DOC
from common.esecuzione import materiali as M
from common.esecuzione import sicurezza as S
from common.esecuzione.modelli_materiali import Documento, Materiale
from common.esecuzione.modelli_sicurezza import Impresa
from common.esecuzione.scadenze import scadenze
from common.models import Base, Ente

OGGI = date(2026, 12, 31)


def doc(tipo="dop", scadenza=None, percorso="48_Esecuzione/x.pdf", **k):
    return N(**({"id": tipo, "tipo": tipo, "scadenza": scadenza, "percorso": percorso, "data": None, "created_at": None, "esito": None} | k))


def materiale(**k):
    return N(**({"esito": "accettato", "posa_il": None, "deciso_il": date(2026, 12, 1), "documenti_richiesti": ["dop"]} | k))


def impresa(**k):
    return N(**({"ruolo": "subappaltatrice", "in_cantiere": True, "inizio": None, "fine": None, "patente_numero": "PC1", "patente_punteggio": 30, "patente_stato": "attiva",
                 "patente_controllo_il": date(2026, 12, 1), "patente_esenzione": None} | k))  # fmt: skip


class Documentazione(unittest.TestCase):
    def test_stato_ai_limiti(self):
        self.assertEqual(DOC.stato(doc(scadenza=OGGI - timedelta(1)), OGGI), DOC.SCADUTO)
        self.assertEqual(DOC.stato(doc(scadenza=OGGI), OGGI), DOC.IN_SCADENZA)  # vale fino a tutto il giorno
        self.assertEqual(DOC.stato(doc(scadenza=OGGI + timedelta(30)), OGGI), DOC.IN_SCADENZA)
        self.assertEqual(DOC.stato(doc(scadenza=OGGI + timedelta(31)), OGGI), DOC.PRESENTE)
        self.assertEqual(DOC.stato(doc(percorso=None), OGGI), DOC.SENZA_FILE)
        self.assertEqual(DOC.stato(doc(percorso=None, scadenza=date(2026, 1, 1)), OGGI), DOC.SCADUTO)

    def test_uno_per_tipo(self):
        vecchio, nuovo = doc("durc", date(2026, 6, 1), id="a"), doc("durc", date(2027, 3, 1), id="b")
        self.assertEqual([r["documento_id"] for r in DOC.controlla(["durc"], [vecchio, nuovo], {}, OGGI, uno_per_tipo=True)], ["b"])
        self.assertEqual([r["stato"] for r in DOC.controlla(["durc"], [vecchio, nuovo], {}, OGGI)], [DOC.SCADUTO, DOC.PRESENTE])


class Materiali(unittest.TestCase):
    def test_che_cosa_manca(self):
        self.assertTrue(M.valuta(materiale(), [doc()], OGGI)["completo"])
        self.assertEqual(M.valuta(materiale(documenti_richiesti=["dop", "certificato"]), [doc()], OGGI)["mancano"], ["Certificato o rapporto di prova: manca"])
        self.assertIn("scaduto (il 30/12/2026)", M.valuta(materiale(), [doc(scadenza=date(2026, 12, 30))], OGGI)["mancano"][0])
        self.assertIn("Decisione sull'accettazione", M.valuta(materiale(esito="in_esame"), [doc()], OGGI)["mancano"])

    def test_dopo_la_posa_la_scadenza_non_conta(self):
        d = [doc(scadenza=date(2026, 12, 10))]
        self.assertTrue(M.valuta(materiale(posa_il=date(2026, 12, 10)), d, OGGI)["completo"])
        self.assertIn("era scaduto alla posa", M.valuta(materiale(posa_il=date(2026, 12, 11)), d, OGGI)["mancano"][0])
        futura = M.valuta(materiale(posa_il=date(2027, 6, 1)), [doc(scadenza=date(2027, 5, 1))], OGGI)
        self.assertIn("prima della posa prevista", futura["avvisi"][0])

    def test_posa_e_decisione(self):
        self.assertEqual(M.valuta(materiale(esito="in_esame", posa_il=OGGI), [doc()], OGGI)["avvisi"], ["Posato senza accettazione"])
        self.assertEqual(M.valuta(materiale(deciso_il=date(2026, 12, 20), posa_il=date(2026, 12, 19)), [doc()], OGGI)["avvisi"], ["Accettato dopo la posa"])
        r = M.valuta(materiale(esito="rifiutato"), [doc(scadenza=date(2020, 1, 1))], OGGI)
        self.assertTrue(r["completo"])
        self.assertFalse(M.valuta(materiale(esito="rifiutato", posa_il=OGGI), [], OGGI)["completo"])

    def test_errori_della_decisione(self):
        e = lambda esito, motivo=None, chi="DL", quando=date(2026, 12, 2), richiesta=date(2026, 12, 1): M.errore_decisione(esito, motivo, chi, quando, richiesta, OGGI)  # noqa: E731
        self.assertIsNone(e("accettato"))
        self.assertIsNone(e("in_esame", chi=None, quando=None))
        self.assertIn("motivo del rifiuto", e("rifiutato", " "))
        self.assertIn("prescrizioni", e("accettato_prescrizioni"))
        self.assertIn("chi ha deciso", e("accettato", chi=" "))
        self.assertIn("prima della richiesta", e("accettato", quando=date(2026, 11, 30)))
        self.assertIn("futuro", e("accettato", quando=date(2027, 1, 1)))


class Cam(unittest.TestCase):
    def test_archivio(self):
        e = M.edizioni()
        self.assertEqual([x["codice"] for x in e], ["2025", "2022"])
        for x in e:
            intera = M.edizione(x["codice"])
            self.assertTrue(all(c["titolo"] and c["riferimento"] for c in intera["criteri"]))
            self.assertLess(x["dal"], x["al"] or date.max)
        self.assertEqual(M.edizione("2022")["al"] + timedelta(1), M.edizione("2025")["dal"])
        self.assertEqual([(x["numero_criteri"], x["da_confrontare"]) for x in e], [(87, 0), (61, 13)])

    def test_criteri_confrontati_con_il_decreto(self):
        nuova, vecchia = ({c["codice"]: c for c in M.edizione(x)["criteri"]} for x in ("2025", "2022"))
        obbligatori = lambda e, capitolo: [k for k, c in e.items() if k.startswith(capitolo + ".") and not c["premiante"]]  # noqa: E731
        self.assertEqual([len(obbligatori(nuova, x)) for x in ("2.1", "2.2", "2.3", "2.4", "2.5", "2.6", "3.1", "3.2")], [3, 9, 17, 18, 4, 0, 7, 0])
        self.assertEqual([len(obbligatori(vecchia, x)) for x in ("2.2", "2.3", "2.4", "2.5", "2.6", "2.7", "3.1")], [2, 13, 14, 14, 4, 0, 6])
        for e in (nuova, vecchia):  # i premianti sono tutti e soli quelli dei gruppi dei premianti
            self.assertTrue(all(c["premiante"] == c["gruppo"].startswith("premianti") for c in e.values()))
        for codice, valore in (("2.4.2", "5%"), ("2.4.4", "75%"), ("2.4.14", "30%"), ("2.5.4", "70%"), ("3.1.4.4", "50%")):
            self.assertIn(valore, nuova[codice]["verifica"])
        self.assertIn("vetro cellulare 50%", vecchia["2.5.7"]["verifica"])  # D.M. 5/8/2024
        self.assertIn("25%", vecchia["3.1.3.4"]["verifica"])
        self.assertEqual({k for k, c in vecchia.items() if c["da_verificare"]},
                         {"2.2.1", "2.2.2", "2.3.1", "2.3.2", "2.3.3", "2.3.4", "2.3.5.1", "2.3.5.2", "2.3.5.3", "2.3.5.4", "3.2.2", "3.2.7", "3.2.8"})  # fmt: skip
        self.assertIn("tre mesi", M.edizione("2025")["transitorio"])

    def test_edizione_proposta(self):
        self.assertEqual([M.proposta(g)[0] for g in (None, date(2022, 12, 3), date(2022, 12, 4), date(2026, 2, 1), date(2026, 2, 2))], [None, None, "2022", "2022", "2025"])

    def risposta(self, **k):
        return N(**({"applicabile": True, "motivo": None, "verificato": False, "verificato_il": None, "verificato_da": None, "prova": None, "prova_documento_id": None, "versione": 1} | k))

    def test_percentuale(self):
        e = M.edizione("2025")
        obbligatori = [c["codice"] for c in e["criteri"] if not c["premiante"]]
        a = M.avanzamento(M.tabella(e, {}))
        self.assertEqual((a["totale"], a["fatti"], a["percentuale"], a["da_decidere"]), (len(obbligatori), 0, 0, len(obbligatori)))
        r = {c: self.risposta(applicabile=False, motivo="Non c'è demolizione") for c in obbligatori[:-1]}
        a = M.avanzamento(M.tabella(e, r))
        self.assertEqual((a["fatti"], a["percentuale"]), (len(obbligatori) - 1, 98))  # mai 100 se ne manca uno
        r[obbligatori[-1]] = self.risposta(verificato=True, prova="Fascicolo, allegato 3")
        self.assertEqual(M.avanzamento(M.tabella(e, r))["percentuale"], 100)
        r["3.2.1"] = self.risposta()  # un premiante offerto entra nel conto
        self.assertEqual(M.avanzamento(M.tabella(e, r))["totale"], len(obbligatori) + 1)

    def test_la_prova_tolta_riapre_il_criterio(self):
        r = {"3.1.1": self.risposta(verificato=True, prova_documento_id="d1")}
        riga = lambda docs: next(x for x in M.tabella(M.edizione("2025"), r, docs) if x["codice"] == "3.1.1")  # noqa: E731
        self.assertEqual((riga({"d1": N(nome="Relazione")})["stato"], riga({"d1": N(nome="Relazione")})["fatto"]), ("Verificato", True))
        self.assertEqual((riga({})["stato"], riga({})["fatto"]), ("Verificato, ma la prova non c'è più", False))

    def test_errori_della_verifica(self):
        self.assertIsNone(M.errore_verifica(None, None, False, None, None))
        self.assertIsNone(M.errore_verifica(True, None, True, None, "d1"))
        self.assertIn("perché", M.errore_verifica(False, "", False, None, None))
        self.assertIn("Prima", M.errore_verifica(None, None, True, "x", None))
        self.assertIn("prova", M.errore_verifica(True, None, True, " ", None))


class Regole(unittest.TestCase):
    def esiti(self, *a):
        return tuple(r.esito for r in S.regole(*a))  # notifica, csp, cse, psc

    def test_numero_di_imprese_e_uomini_giorno(self):
        self.assertEqual(self.esiti(None, 0, None), (S.NON_VERIFICABILE,) * 4)
        self.assertEqual(self.esiti(None, 1, 50), (S.NON_VERIFICABILE,) * 4)  # una registrata non dice che sarà l'unica
        self.assertEqual(self.esiti(None, 1, 200), (S.SI, S.NON_VERIFICABILE, S.NON_VERIFICABILE, S.NON_VERIFICABILE))
        self.assertEqual(self.esiti(None, 2, None), (S.SI,) * 4)
        self.assertEqual(self.esiti(1, 0, None), (S.NON_VERIFICABILE, S.NO, S.NO, S.NO))
        self.assertEqual(self.esiti(1, 1, 199), (S.NO, S.NO, S.NO, S.NO))
        self.assertEqual(self.esiti(1, 1, 200), (S.SI, S.NO, S.NO, S.NO))
        self.assertEqual(self.esiti(3, 1, 0), (S.SI,) * 4)

    def test_seconda_impresa_non_prevista(self):
        r = {x.chiave: x for x in S.regole(1, 2, 10)}
        self.assertEqual((r["notifica"].esito, r["csp"].esito, r["cse"].esito, r["psc"].esito), (S.SI, S.NO, S.SI, S.SI))
        self.assertIn("lettera b)", r["notifica"].motivo)
        self.assertTrue(all(x.motivo and x.riferimento for x in r.values()))

    def test_esito_leggibile(self):
        self.assertEqual({r.come_dict()["esito_nome"] for r in S.regole(1, 1, 200)} | {r.come_dict()["esito_nome"] for r in S.regole(None, 0, None)}, {"Sì", "No", "Non verificabile: manca un dato"})

    def test_patente(self):
        p = lambda **k: S.patente(impresa(**k), OGGI)[0]  # noqa: E731
        self.assertEqual([p(), p(patente_punteggio=15), p(patente_punteggio=14), p(patente_punteggio=0)], ["ok", "ok", "errore", "errore"])
        self.assertEqual([p(patente_numero=None), p(patente_punteggio=None), p(patente_controllo_il=None)], ["manca"] * 3)
        self.assertEqual(p(patente_punteggio=10, patente_numero=None), "errore")  # i crediti che non bastano si dicono anche se manca il numero
        self.assertEqual([p(patente_stato="sospesa"), p(patente_esenzione="soa_iii", patente_numero=None), p(patente_esenzione="soa_iii", patente_controllo_il=None)], ["errore", "ok", "manca"])
        self.assertEqual(p(in_cantiere=False, ruolo="affidataria"), "non_serve")

    def test_documenti_dell_impresa(self):
        completi = [doc("pos", esito="idoneo"), doc("itp"), doc("durc", date(2027, 3, 1))]
        self.assertTrue(S.valuta(impresa(), completi, OGGI, S.SI)["in_regola"])
        self.assertEqual(S.valuta(impresa(), [], OGGI, S.SI)["problemi"], ["POS: manca", "Idoneità tecnico-professionale: manca", "DURC: manca"])
        self.assertNotIn("pos", S.richiesti(impresa(ruolo="autonomo")))
        self.assertNotIn("pos", S.richiesti(impresa(ruolo="affidataria", in_cantiere=False)))
        senza = [doc("pos"), *completi[1:]]
        self.assertEqual(S.valuta(impresa(), senza, OGGI, S.SI)["problemi"], ["POS: manca la verifica del CSE"])
        self.assertTrue(S.valuta(impresa(), senza, OGGI, S.NO)["in_regola"])
        self.assertIn("non controllata", S.valuta(impresa(), senza, OGGI, S.NON_VERIFICABILE)["avvisi"][0])
        self.assertEqual(S.valuta(impresa(), [doc("pos", esito="da_integrare"), *completi[1:]], OGGI, S.NO)["problemi"], ["POS: il CSE ha chiesto di integrarlo"])
        scaduto = S.valuta(impresa(), [*completi[:2], doc("durc", date(2026, 12, 30))], OGGI, S.SI)
        self.assertEqual(scaduto["problemi"], ["DURC: scaduto il 30/12/2026"])
        self.assertEqual(S.valuta(impresa(fine=date(2026, 12, 30)), [], OGGI, S.SI)["problemi"], [])  # ha finito

    def test_il_pos_nuovo_va_riverificato(self):
        pos = [doc("pos", esito="idoneo", data=date(2026, 5, 1)), doc("pos", data=date(2026, 9, 1), id="nuovo"), doc("itp"), doc("durc", date(2027, 3, 1))]
        self.assertEqual(S.valuta(impresa(), pos, OGGI, S.SI)["problemi"], ["POS: manca la verifica del CSE"])

    def test_durc_e_notifica(self):
        self.assertEqual(S.scadenza_durc(date(2026, 9, 2)), date(2026, 12, 31))
        campi = S.notifica({"cse_dovuto": S.NO, "csp_dovuto": S.SI, "imprese_previste": 2, "autonomi_previsti": 0, "imprese": [S.riga_impresa("Alfa", "01234567890", "subappaltatrice")]})
        self.assertEqual([c["numero"] for c in campi], list(range(1, 14)))
        self.assertEqual((campi[5]["manca"], campi[6]["valore"], campi[10]["valore"], campi[0]["manca"]), (True, "Non dovuto", "2 imprese, 0 lavoratori autonomi", False))
        self.assertIn("in subappalto", campi[11]["valore"])
        self.assertEqual([S.notifica_da_aggiornare(*x) for x in ((None, [1]), ([1], [1]), ([1, 2], [1]), ([1], [1, 2]))], [False, False, False, True])


class Scadenze(unittest.IsolatedAsyncioTestCase):
    async def test_scadenze(self):
        motore = create_async_engine("sqlite+aiosqlite://")
        async with motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(motore)
        async with async_sessionmaker(motore, expire_on_commit=False)() as db:
            e, altro = Ente(codice="a", nome="Azienda USL di Esempio"), Ente(codice="b", nome="Altro")
            db.add_all([e, altro])
            await db.flush()

            def m(id_, **k):
                return Materiale(**({"id": id_, "ente_id": e.id, "contratto_id": 1, "nome": id_} | k))

            def d(ambito, oggetto, scadenza, **k):
                return Documento(**({"ente_id": e.id, "contratto_id": 1, "ambito": ambito, "oggetto_id": oggetto, "tipo": "dop", "nome": "x", "scadenza": scadenza} | k))

            g = date(2027, 1, 15)
            db.add_all([m("vale"), m("posato", posa_il=date(2026, 1, 1)), m("rifiutato", esito="rifiutato"), m("altrove", contratto_id=2), m("estraneo", ente_id=altro.id)])
            db.add_all([d("materiale", x, g) for x in ("vale", "posato", "rifiutato")] + [d("materiale", "altrove", g, contratto_id=2), d("materiale", "estraneo", g, ente_id=altro.id)])
            db.add_all([Impresa(id="i1", ente_id=e.id, contratto_id=1, operatore_id=1, ruolo="affidataria"),
                        Impresa(id="i2", ente_id=e.id, contratto_id=1, operatore_id=2, ruolo="subappaltatrice", fine=date(2026, 6, 1))])  # fmt: skip
            db.add_all([d("impresa", "i1", date(2026, 5, 1), tipo="durc"), d("impresa", "i1", date(2026, 12, 1), tipo="durc", id="ultimo"), d("impresa", "i2", g, tipo="durc")])
            await db.flush()
            r = await scadenze(db, e.id, ["1"], oggi=OGGI)
            self.assertEqual([(x["data"], x["tipo"], x["scaduta"], x["contratto_id"]) for x in r],
                             [(date(2026, 12, 1), "durc", True, 1), (g, "certificato_materiale", False, 1)])  # fmt: skip
            self.assertEqual(r[0]["documento_id"], "ultimo")
            self.assertEqual(len(await scadenze(db, e.id, [1, 2], oggi=OGGI)), 3)
            self.assertEqual(await scadenze(db, e.id, [], oggi=OGGI), [])
        await motore.dispose()


if __name__ == "__main__":
    unittest.main()
