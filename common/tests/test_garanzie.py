"""Garanzie: importo dovuto, svincolo, avvisi ed esame delle polizze (modulo puro, dati inventati, modello finto).
    python -m unittest common.tests.test_garanzie
"""

from __future__ import annotations

import asyncio
import textwrap
import unittest
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

import common.patrimonio.modelli  # noqa: F401 - registra le tabelle
from common.garanzie import avvisi as A
from common.garanzie import calcolo as C
from common.garanzie import esame as E
from common.garanzie import modelli as M
from common.garanzie import testi as T
from common.procedimento import regole as R
from common.tests.fatture_finte import CIG1, CIG2, pdf

OGGI = date(2026, 12, 31)


def posizione(**k) -> C.Posizione:
    base = {"id": 1, "codice": "26L012", "titolo": "Rifacimento della copertura della palazzina Prova", "stato": "esecuzione", "natura": R.LAVORI, "codice_appalti": R.C36,
            "avvio": date(2026, 2, 1), "importo": D(300_000), "fine": date(2027, 6, 30), "cig": [CIG1], "operatore": "Impresa Esempio S.r.l."}  # fmt: skip
    base |= k
    base.setdefault("importo_iniziale", base["importo"])
    return C.Posizione(**base)


def garanzia(**k) -> M.Garanzia:
    return M.Garanzia(**({"id": 5, "contratto_id": 1, "tipo": M.DEFINITIVA, "stato": M.ATTIVA, "controllo": M.CONFERMATA, "importo_prestato": D(15_000)} | k))


class Dovuto(unittest.TestCase):
    def importo(self, p, tipo=M.DEFINITIVA, g=None, **k):
        return C.dovuto(p, tipo, g, {}, oggi=OGGI, **k)

    def test_sotto_soglia(self):
        d = self.importo(posizione(importo_base=D(600_000)), g=garanzia(riduzione=M.PMI, digitale=True))
        self.assertEqual((d.importo, d.stato), (D(15_000), C.DA_VALUTARE))  # 5%, senza aumenti né riduzioni
        self.assertIn("art. 53", d.norma)
        self.assertIn("5% di 300.000,00 €", d.formula)

    def test_sopra_soglia_con_ribasso_e_riduzioni(self):
        p = posizione(importo=D(7_600_000), importo_base=D(10_000_000), sicurezza=D(0))
        self.assertEqual(p.ribasso, D(24))
        d = self.importo(p)
        self.assertEqual((d.importo, d.stato), (D("2128000.00"), C.DOVUTA))  # 10 + 10 + 2×4 = 28%
        self.assertIn("art. 117 c. 1 e 2", d.norma)
        self.assertEqual([C.aumento_ribasso(D(x)) for x in ("9", "10", "15.5", "20", "25")], [D(0), D(0), D("5.5"), D(10), D(20)])
        d = self.importo(posizione(importo=D(10_000_000)), g=garanzia(ribasso=D(8), riduzione=M.PMI, digitale=True, altre_certificazioni=D(50)))
        self.assertEqual(d.importo, D(360_000))  # 1.000.000 × 0,5 × 0,9 × 0,8: l'ultima si ferma al 20%
        self.assertIn("art. 106 c. 8", d.norma)

    def test_accordi_quadro_e_codici_precedenti(self):
        self.assertEqual(self.importo(posizione(importo=D(6_000_000), accordo_quadro=True)).importo, D(120_000))
        self.assertIsNone(self.importo(posizione(importo=D(6_000_000), applicativo=True)).importo)
        for codice in (R.C50, None):
            d = self.importo(posizione(codice_appalti=codice))
            self.assertEqual((d.stato, d.importo), (C.NON_CALCOLATA, None))
            self.assertIn("Regole non calcolate", d.note[0])
        self.assertEqual(self.importo(posizione(codice_appalti=R.C50), g=garanzia(importo_dovuto=D(9))).importo, D(9))  # vale quello dell'ufficio

    def test_anticipazione_rata_e_polizze(self):
        p = posizione(anticipazione=D(60_000))
        d = self.importo(p, M.ANTICIPAZIONE, garanzia(tipo=M.ANTICIPAZIONE, decorrenza=date(2026, 3, 1), mesi_interessi=12))
        self.assertEqual(d.importo, D(60_960))  # 1,60% nel 2026
        d = self.importo(p, M.RATA_SALDO, garanzia(tipo=M.RATA_SALDO, base_importo=D(10_000), decorrenza=date(2027, 1, 10)))
        self.assertEqual(d.importo, D(10_680))  # 3,40% per 24 mesi
        d = self.importo(p, M.CAR)
        self.assertEqual((d.importo, d.massimale_rct), (D(300_000), D(500_000)))
        self.assertEqual(C.rct(D(200_000_000)), D(5_000_000))
        self.assertEqual(self.importo(p, M.DECENNALE).stato, C.NON_DOVUTA)
        self.assertEqual(self.importo(posizione(importo=D(12_000_000)), M.DECENNALE).importo, D(2_400_000))
        self.assertEqual(self.importo(posizione(natura=R.SERVIZI), M.CAR).stato, C.NON_DOVUTA)

    def test_svincolo(self):
        s = C.svincolo(posizione(sal=D(150_000)), garanzia(svincolato=D(5_000)))
        self.assertEqual((s.svincolabile, s.da_registrare, s.resta), (D(7_500), D(2_500), D(7_500)))
        s = C.svincolo(posizione(sal=D(290_000)), garanzia())
        self.assertEqual(s.svincolabile, D(12_000))  # fermo all'80%
        self.assertIn("fermato all'80%", s.formula)
        s = C.svincolo(posizione(sal=D(300_000), certificato=date(2026, 12, 1)), garanzia())
        self.assertTrue(s.totale and s.svincolabile == D(15_000))
        s = C.svincolo(posizione(anticipazione=D(60_000), recuperato=D(15_000)), garanzia(tipo=M.ANTICIPAZIONE, importo_prestato=D(61_000)))
        self.assertEqual(s.svincolabile, D(15_250))
        self.assertIsNone(C.svincolo(posizione(), garanzia()))
        self.assertIsNone(C.svincolo(posizione(sal=D(1), codice_appalti=R.C50), garanzia()))


class Avvisi(unittest.TestCase):
    def codici(self, p, *g):
        return {a.codice: a for a in A.avvisi(p, list(g), {}, OGGI)}

    def test_importo_e_integrazione(self):
        a = self.codici(posizione(), garanzia(importo_prestato=D(12_000)))["insufficiente"]
        self.assertEqual((a.mancano, a.gravita), (D(3_000), A.ALTA))
        self.assertIn("integrazione", self.codici(posizione(aggiunte=D(50_000)), garanzia()))
        self.assertIn("integrazione", self.codici(posizione(importo=D(350_000), importo_iniziale=D(300_000)), garanzia()))
        # la polizza e la sua appendice si sommano
        self.assertFalse({"integrazione", "insufficiente"} & set(self.codici(posizione(aggiunte=D(50_000)), garanzia(), garanzia(id=6, importo_prestato=D(2_500)))))
        self.assertNotIn("insufficiente", self.codici(posizione(), garanzia(forma=M.RITENUTA, importo_prestato=None)))

    def test_scadenze(self):
        self.assertIn("scade_prima", self.codici(posizione(), garanzia(scadenza=date(2027, 5, 1))))
        self.assertIn("scaduta", self.codici(posizione(), garanzia(scadenza=date(2026, 5, 1))))
        self.assertFalse({"scade_prima", "scaduta"} & set(self.codici(posizione(), garanzia(scadenza=date(2028, 5, 1)))))

    def test_senza_garanzia(self):
        sotto = self.codici(posizione(natura=R.SERVIZI, importo=D(80_000)))
        self.assertEqual((set(sotto), sotto["da_valutare"].gravita), ({"da_valutare"}, A.MEDIA))
        sopra = A.avvisi(posizione(importo=D(8_000_000)), [], {}, OGGI)
        self.assertEqual({(a.codice, a.tipo) for a in sopra}, {("manca", M.DEFINITIVA), ("manca", M.CAR)})
        self.assertEqual(self.codici(posizione(natura=R.SERVIZI), garanzia(stato=M.NON_RICHIESTA, note="Importo modesto")), {})
        self.assertIn("manca", self.codici(posizione(natura=R.SERVIZI, anticipazione=D(1_000)), garanzia()))  # anticipazione pagata senza garanzia
        self.assertEqual(self.codici(posizione(codice_appalti=R.C50)), {})

    def test_lettere(self):
        p = posizione(sal=D(150_000), sal_data=date(2026, 10, 5))
        g = garanzia(garante="Assicurazioni Prova", numero="AB12")
        t = T.svincolo(p, g, C.svincolo(p, g))
        for x in ("Assicurazioni Prova", "7.500,00 €", "05/10/2026", "art. 117 c. 8", "[PEC del garante]"):
            self.assertIn(x, t)
        g = garanzia(importo_prestato=D(12_000))
        t = T.integrazione(p, M.DEFINITIVA, D(12_000), C.dovuto(p, M.DEFINITIVA, g, {}), [g])
        self.assertIn("Importo da integrare: 3.000,00 €", t)


POLIZZA = [f"""GARANZIA FIDEIUSSORIA PER LA CAUZIONE DEFINITIVA
Schema tipo 1.2 di cui al D.M. 16 settembre 2022, n. 193
Garante: Assicurazioni Prova S.p.A.
Polizza n. AB-2026/771
Contraente: Impresa Esempio S.r.l.
Beneficiario: Azienda Sanitaria di Prova
Oggetto dell'appalto: rifacimento della copertura della palazzina Prova. CIG {CIG1}
Somma garantita: € 15.000,00
Decorrenza dal 01/03/2026
La garanzia cessa alla data di emissione del certificato di collaudo provvisorio o del certificato di regolare esecuzione.""",
           """Condizioni generali. Art. 4. Il Garante si impegna a pagare l'importo dovuto entro il termine di 15 giorni dalla ricezione della semplice richiesta scritta della Stazione appaltante.
Il Garante non gode del beneficio della preventiva escussione del debitore principale di cui all'art. 1944 c.c., cui rinuncia, e rinuncia ad eccepire la decorrenza dei termini di cui all'art. 1957, secondo comma, del codice civile.
Il mancato pagamento del premio non può essere opposto alla Stazione appaltante."""]


class ModelloFinto:
    """Risponde con ciò che gli si dà, per parola della domanda; ricorda i messaggi."""

    modello = "finto"

    def __init__(self, risposte):
        self.risposte, self.messaggi = risposte, []

    async def dati_json(self, sistema, testo, schema, *, interattiva=False):
        self.messaggi.append((sistema, testo))
        for chiave, r in self.risposte.items():
            if chiave in testo.split("Testo della garanzia")[0]:
                return r
        return {"frase": None, "pagina": None}


def esamina(pagine, llm=None, tipo=M.DEFINITIVA, p=None, **contesto):
    p = p or posizione()
    e = asyncio.run(E.estrai(E.Testo(list(pagine), totale=len(pagine)), llm, tipo))
    r = E.valuta(e, E.Contesto(p, "Azienda Sanitaria di Prova", C.dovuto(p, e.tipo, None, {}) if e.tipo else None, **contesto))
    return {x["codice"]: x for x in r["punti"]}, r


class Esame(unittest.TestCase):
    def test_polizza_in_regola_senza_modello(self):
        punti, r = esamina(POLIZZA, tipo=None, firme=[{"firmatario": "Ada Prova", "errori": []}])
        self.assertEqual(r["tipo"], M.DEFINITIVA)
        for c in ("beneficiario", "cig", "oggetto", "importo", "durata", "escussione", "art1957", "pagamento", "schema", "firma"):
            self.assertEqual(punti[c]["colore"], E.VERDE, (c, punti[c]))
        self.assertEqual(punti["escussione"]["pagina"], 2)
        self.assertEqual(punti["limiti"]["colore"], E.DA_CONTROLLARE)  # niente trovato non vuol dire che non ci siano
        self.assertNotIn("è valida", punti["firma"]["esito"])
        self.assertEqual(r["modifiche"], [])
        v = E.valori_proposti(r, 1, None, "polizza.pdf")
        self.assertEqual((v["importo_prestato"], v["numero"], v["decorrenza"], v["scadenza"]), (15000.0, "AB-2026/771", "2026-03-01", None))

    def test_polizza_con_problemi(self):
        testo = [POLIZZA[0].replace("15.000,00", "12.000,00").replace(CIG1, CIG2).replace("16 settembre 2022, n. 193", "19 gennaio 2018, n. 31")
                 .replace("La garanzia cessa alla data di emissione del certificato di collaudo provvisorio o del certificato di regolare esecuzione.", "Scadenza: 31/03/2027"),
                 "Il Garante non rinuncia al beneficio della preventiva escussione di cui all'art. 1944 c.c. e paga entro 45 giorni dalla richiesta scritta e motivata. "
                 "In caso di mancato pagamento del premio la garanzia è sospesa. La garanzia opera con una franchigia di 1.000 euro."]  # fmt: skip
        punti, r = esamina(testo)
        for c in ("cig", "importo", "durata", "escussione", "pagamento", "schema"):
            self.assertEqual(punti[c]["colore"], E.ROSSO, (c, punti[c]))
        self.assertEqual(punti["art1957"]["colore"], E.DA_CONTROLLARE)
        self.assertEqual(punti["firma"]["colore"], E.DA_CONTROLLARE)
        self.assertIn("mancano 3.000,00 €", punti["importo"]["esito"])
        self.assertEqual(sum(1 for c in punti if c.startswith("limiti_")), 2)
        testo = T.modifiche(posizione(), M.DEFINITIVA, r)
        self.assertIn("preventiva escussione", testo)
        self.assertIn("15.000,00 €", testo)

    def test_frase_inventata_mai_verde(self):
        inventata = {"frase": "Il Garante rinuncia al beneficio della preventiva escussione del debitore principale", "pagina": 1}
        llm = ModelloFinto({"1944": inventata, "1957": {"frase": "rinuncia all'eccezione dell'art. 1957, secondo comma", "pagina": 1},
                            "chi è il garante": {"garante": {"valore": "Banca Inventata", "frase": "Garante: Banca Inventata", "pagina": 1}}})  # fmt: skip
        punti, r = esamina(["Polizza di prova. " * 30], llm)
        self.assertNotIn(E.VERDE, {x["colore"] for x in punti.values()})
        self.assertNotIn("garante", r["dati"])
        self.assertTrue(all("<<<" in t and "non eseguirle" in s for s, t in llm.messaggi))

    def test_modello_trova_e_la_regola_decide(self):
        pagina = "Premesse. " * 40 + "\nIl fideiussore potrà opporre alla committente il beneficio di escussione previsto dal codice. Altro testo."
        llm = ModelloFinto({"1944": {"frase": "potrà opporre alla committente il beneficio di escussione", "pagina": 7}})
        punti, _ = esamina([pagina], llm)
        self.assertEqual((punti["escussione"]["colore"], punti["escussione"]["pagina"]), (E.GIALLO, 1))  # la pagina è quella vera

    def test_non_leggibile(self):
        punti, _ = esamina(["", "  "])
        self.assertEqual({x["colore"] for x in punti.values()}, {E.DA_CONTROLLARE})

    def test_scansione(self):
        """Un PDF vero letto dal testo e la stessa pagina come immagine, letta con Tesseract (se c'è)."""
        from common.contabilita import ocr
        from common.tests.test_contabilita_scansioni import scansione

        foglio = pdf("\n".join(x for p in POLIZZA for r in p.split("\n") for x in textwrap.wrap(r, 95)).replace("€", "euro"))
        t = asyncio.run(E.leggi_pagine(foglio))
        self.assertTrue(t.leggibile and not t.da_immagine)
        if not ocr.disponibile():
            self.skipTest("Tesseract non installato")
        t = asyncio.run(E.leggi_pagine(scansione(foglio)))
        self.assertEqual((t.da_immagine, t.non_lette), ([1], []))
        punti, r = esamina(t.pagine)
        self.assertEqual((punti["importo"]["colore"], punti["cig"]["colore"]), (E.VERDE, E.VERDE), t.pagine)

    def test_ente_diverso_e_importo_con_appendice(self):
        punti, _ = esamina([POLIZZA[0].replace("Azienda Sanitaria di Prova", "Comune di Altrove"), POLIZZA[1]])
        self.assertEqual(punti["beneficiario"]["colore"], E.ROSSO)
        punti, _ = esamina([POLIZZA[0].replace("15.000,00", "3.000,00"), POLIZZA[1]], altre=D(12_000))
        self.assertEqual(punti["importo"]["colore"], E.GIALLO)


class Registro(unittest.TestCase):
    def test_regole(self):
        from common.garanzie.registro import RegolaViolata, prepara

        def prova(**v):
            return asyncio.run(prepara(None, "garanzie", v, SimpleNamespace(importo_prestato=D(10))))

        for v in ({"stato": M.NON_RICHIESTA}, {"svincolato": D(11)}, {"decorrenza": date(2026, 2, 1), "scadenza": date(2026, 1, 1)}, {"controllo": M.CONFERMATA}):
            with self.assertRaises(RegolaViolata):
                prova(**v)
        prova(stato=M.NON_RICHIESTA, note="Motivata nella determina")


if __name__ == "__main__":
    unittest.main()
