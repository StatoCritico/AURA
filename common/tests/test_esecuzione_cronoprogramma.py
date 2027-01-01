"""Cronoprogramma dei lavori: date dai legami, percorso critico, gruppi, spostamenti, curva e pagamenti, foglio, MS Project, PDF.
    python -m unittest common.tests.test_esecuzione_cronoprogramma
"""

from __future__ import annotations

import itertools
import random
import unittest
from datetime import date, timedelta
from decimal import Decimal as D

from common.esecuzione import cronoprogramma as C
from common.esecuzione import cronoprogramma_economia as E
from common.esecuzione import cronoprogramma_file as F
from common.esecuzione.cronoprogramma import Attivita, CronoprogrammaNonValido, Legame
from common.esecuzione.cronoprogramma_pdf import gantt
from common.patrimonio import fogli

G = date(2027, 3, 1)


def a(id_, durata=None, *legami, **k):
    return Attivita(id_, k.pop("codice", id_), k.pop("nome", f"Lavoro {id_}"), durata=durata, predecessori=[Legame(*(x if isinstance(x, tuple) else (x,))) for x in legami],
                    importo=D(k.pop("importo")) if "importo" in k else None, avanzamento=D(k.pop("avanzamento", 0)), **k)  # fmt: skip


def elenco(*att):
    for i, x in enumerate(att):
        x.ordine = i
    return list(att)


def calcola(*att, inizio=G):
    e = C.calcola(elenco(*att), inizio)
    return e, {x.id: x for x in e.attivita}


def giorni(x):
    return (x.inizio, x.fine)


class Date(unittest.TestCase):
    def test_catena_e_critico(self):
        e, r = calcola(a("A", 10), a("B", 5, "A"), a("C", 2, "A"), a("D", 1, "B", "C"))
        self.assertEqual(giorni(r["A"]), (date(2027, 3, 1), date(2027, 3, 10)))
        self.assertEqual(giorni(r["B"]), (date(2027, 3, 11), date(2027, 3, 15)))
        self.assertEqual(giorni(r["D"]), (date(2027, 3, 16), date(2027, 3, 16)))
        self.assertEqual([r[k].margine for k in "ABCD"], [0, 0, 3, 0])
        self.assertEqual([r[k].critica for k in "ABCD"], [True, True, False, True])
        self.assertEqual((e.inizio, e.fine, e.durata, e.violati), (G, date(2027, 3, 16), 16, []))

    def test_ritardi_e_inizio_inizio(self):
        _, r = calcola(a("A", 10), a("B", 5, ("A", "FI", 3)), a("C", 4, ("A", "II", 2)), a("D", 4, ("A", "FI", -4)), a("E", 1, ("A", "II")))
        self.assertEqual(r["B"].inizio, date(2027, 3, 14))
        self.assertEqual(r["C"].inizio, date(2027, 3, 3))
        self.assertEqual(r["D"].inizio, date(2027, 3, 7))
        self.assertEqual(r["E"].inizio, G)
        self.assertEqual(r["A"].margine, 0)
        self.assertTrue(r["A"].critica and r["B"].critica)

    def test_vincolo(self):
        _, r = calcola(a("A", 10), a("B", 5, "A", vincolo=date(2027, 3, 20)), a("C", 5, "A", vincolo=date(2027, 3, 5)), a("D", 5, vincolo=date(2027, 2, 1)))
        self.assertEqual(r["B"].inizio, date(2027, 3, 20))
        self.assertEqual(r["C"].inizio, date(2027, 3, 11))  # prima vince il legame
        self.assertEqual(r["D"].inizio, date(2027, 2, 1))
        self.assertEqual(r["A"].margine, 9)

    def test_data_fissa_viola(self):
        e, r = calcola(a("A", 10), a("B", 5, "A", vincolo=date(2027, 3, 8), fissa=True), a("C", 5, "A", vincolo=date(2027, 3, 11), fissa=True))
        self.assertEqual(r["B"].inizio, date(2027, 3, 8))
        self.assertEqual([(v.attivita, v.precede, v.giorni) for v in e.violati], [("B", "A", 3)])
        self.assertIn("3 giorni dopo", e.violati[0].messaggio)

    def test_cardine(self):
        e, r = calcola(a("consegna", 0, cardine=True), a("A", 10, "consegna"), a("fine", 0, "A", cardine=True), a("B", 3, "fine"), a("poi", 0, ("A", "FI", 5), cardine=True))
        self.assertEqual(giorni(r["consegna"]), (G, G))
        self.assertEqual(r["A"].inizio, G)  # lo stesso giorno della consegna
        self.assertEqual(giorni(r["fine"]), (date(2027, 3, 10), date(2027, 3, 10)))  # l'ultimo giorno di A
        self.assertEqual(r["B"].inizio, date(2027, 3, 11))
        self.assertEqual(r["poi"].inizio, date(2027, 3, 15))
        self.assertEqual(e.fine, date(2027, 3, 15))
        e, _ = calcola(a("A", 10), a("f", 0, "A", cardine=True, vincolo=date(2027, 3, 10), fissa=True), a("g", 0, "A", cardine=True, vincolo=date(2027, 3, 9), fissa=True))
        self.assertEqual([(v.attivita, v.giorni) for v in e.violati], [("g", 1)])

    def test_senza_durata(self):
        e, r = calcola(a("A"), a("B", 5, "A"))
        self.assertEqual((giorni(r["A"]), r["B"].inizio, e.senza_durata), ((G, None), G, 1))

    def test_cicli(self):
        with self.assertRaises(CronoprogrammaNonValido) as c:
            calcola(a("A", 1, "C"), a("B", 1, "A"), a("C", 1, "B"), a("D", 1))
        self.assertIn("in tondo", str(c.exception))
        self.assertIn("«B Lavoro B» → «C Lavoro C» → «A Lavoro A» → «B Lavoro B»", str(c.exception))
        with self.assertRaises(CronoprogrammaNonValido):
            calcola(a("A", 1, "A"))
        with self.assertRaises(CronoprogrammaNonValido):  # legata al suo gruppo
            calcola(a("G"), a("A", 1, "G", padre_id="G"))
        with self.assertRaises(CronoprogrammaNonValido):  # il gruppo legato a una sua attività
            calcola(a("G", None, "A"), a("A", 1, padre_id="G"))

    def test_fuori_dagli_anni(self):
        with self.assertRaises(CronoprogrammaNonValido):
            calcola(*(a(f"x{i}", 20000, *([f"x{i - 1}"] if i else [])) for i in range(5)))

    def test_gruppi(self):
        e, r = calcola(a("G", importo="999"), a("A", 10, padre_id="G", importo="100", avanzamento=50), a("B", 5, "A", padre_id="G", importo="300"),
                       a("H", None, "G"), a("C", 4, padre_id="H", importo="50"), a("D", 2, "C", padre_id="H"))  # fmt: skip
        self.assertEqual((giorni(r["G"]), r["G"].durata, r["G"].importo, r["G"].avanzamento), ((G, date(2027, 3, 15)), 15, D(400), D("12.50")))
        self.assertEqual(r["C"].inizio, date(2027, 3, 16))  # il legame del gruppo vale per le sue attività
        self.assertEqual(r["D"].inizio, date(2027, 3, 20))
        self.assertEqual((r["H"].gruppo, r["H"].critica, r["A"].livello, e.importo), (True, True, 1, D(450)))
        with self.assertRaises(CronoprogrammaNonValido):
            calcola(a("G"), a("A", 1, padre_id="G"), a("B", 1, ("G", "II")))

    def test_avanzamento_con_le_durate(self):
        e, _ = calcola(a("A", 30, avanzamento=100, importo="5"), a("B", 10))
        self.assertEqual(e.avanzamento, D(75))  # a B manca l'importo: si pesa con le durate
        self.assertEqual(calcola(a("A", 0, cardine=True, avanzamento=100))[0].avanzamento, D(100))
        self.assertEqual(calcola()[0].avanzamento, D(0))

    def test_contro_forza_bruta(self):
        """Margini e date uguali a un calcolo ingenuo, su reti a caso senza gruppi né cardini."""
        caso = random.Random(7)
        for _ in range(60):
            n = caso.randint(2, 9)
            att = [a(str(i), caso.randint(1, 9), *[(str(j), caso.choice(["FI", "II"]), caso.randint(-2, 4)) for j in range(i) if caso.random() < 0.35]) for i in range(n)]
            _, r = calcola(*att)

            def fine_con(rinvio_di=None, giorni_=0, att=att, r=r):
                parte = {}
                for x in att:
                    v = [(parte[p.da] + (int(r[p.da].durata) if p.tipo == "FI" else 0)) + p.ritardo for p in x.predecessori]
                    parte[x.id] = max(v, default=0) + (giorni_ if x.id == rinvio_di else 0)
                return parte, max(parte[x.id] + x.durata for x in att)

            parte, fine = fine_con()
            for x in att:
                self.assertEqual((r[x.id].inizio - G).days, parte[x.id])
                m = r[x.id].margine
                self.assertEqual(fine_con(x.id, m)[1], fine)
                self.assertGreater(fine_con(x.id, m + 1)[1], fine)


class Struttura(unittest.TestCase):
    def test_muovi(self):
        att = elenco(a("G"), a("A", 1, padre_id="G"), a("B", 1, padre_id="G"), a("H", 1), a("I", 1))

        def forma(x):
            return [(y.id, y.livello) for y in x]

        self.assertEqual(forma(C.muovi(att, "B", "su")), [("G", 0), ("B", 1), ("A", 1), ("H", 0), ("I", 0)])
        self.assertEqual(forma(C.muovi(att, "G", "giu")), [("H", 0), ("G", 0), ("A", 1), ("B", 1), ("I", 0)])
        self.assertEqual(forma(C.muovi(att, "H", "dentro")), [("G", 0), ("A", 1), ("B", 1), ("H", 1), ("I", 0)])
        self.assertEqual(forma(C.muovi(att, "A", "fuori")), [("G", 0), ("B", 1), ("A", 0), ("H", 0), ("I", 0)])
        for id_, verso in (("A", "su"), ("I", "giu"), ("A", "dentro"), ("G", "fuori")):
            with self.assertRaises(CronoprogrammaNonValido):
                C.muovi(att, id_, verso)

    def test_inserisci_e_togli(self):
        att = elenco(a("G"), a("A", 1, padre_id="G"), a("H", 1, "A", "G"))
        n = C.inserisci(att, a("N", 1), "G")
        self.assertEqual([x.id for x in n], ["G", "A", "N", "H"])
        self.assertEqual(next(x for x in C.inserisci(att, a("N", 1), "A") if x.id == "N").padre_id, "G")
        resto, via, legami = C.togli(att, "G")
        self.assertEqual(([x.id for x in resto], via, legami, resto[0].predecessori), (["H"], {"G", "A"}, 2, []))
        self.assertEqual(C.codice_nuovo([a("x", codice="9"), a("y", codice="A100"), a("z", codice="12")]), "13")

    def test_gruppo_rimasto_vuoto(self):
        prima = C.calcola(elenco(a("G"), a("A", 5, padre_id="G", importo="100", avanzamento=50)), G).attivita
        dopo = C.muovi(prima, "A", "fuori")
        self.assertEqual([x.id for x in C.non_piu_gruppi(prima, dopo)], ["G"])
        e = C.calcola(dopo, G)
        self.assertEqual((e.importo, e.senza_durata), (D(100), 1))  # l'importo non si conta due volte

    def test_giro_di_padri(self):
        r = C.ordina(elenco(a("A", padre_id="B"), a("B", padre_id="A"), a("C", padre_id="manca")))
        self.assertEqual({x.id for x in r}, {"A", "B", "C"})

    def test_legami_a_parole(self):
        codici = {"3": "x3", "5": "x5", "a-1": "xa1", "a": "xa", "fi": "xfi"}
        self.assertEqual(C.leggi_legami("3; 5II+10, a-1", codici), [Legame("x3"), Legame("x5", "II", 10), Legame("xa1")])
        self.assertEqual(C.leggi_legami("A-2 gg", codici), [Legame("xa", "FI", -2)])
        self.assertEqual(C.leggi_legami("A-1+5; 3FS; 5 ss - 2; fi", codici), [Legame("xa1", "FI", 5), Legame("x3"), Legame("x5", "II", -2), Legame("xfi")])
        self.assertEqual(C.leggi_legami(None, codici), [])
        for t in ("9", "3FF", "3;3", "3+9999"):
            with self.assertRaises(CronoprogrammaNonValido):
                C.leggi_legami(t, codici)
        self.assertEqual(C.scrivi_legami([Legame("x3"), Legame("x5", "II", 10), Legame("xa", "FI", -2)], {"x3": "3", "x5": "5", "xa": "A"}), "3; 5II+10; A-2")

    def test_dal_computo(self):
        conta = itertools.count(1)
        r = C.dai_gruppi([{"nome": "Edile > Scavi", "importo": D("10.005")}, {"nome": "Edile", "importo": D(5)}, {"nome": "Impianti", "importo": D(7)}, {"nome": "", "importo": D(1)}],
                         elenco(a("z", codice="4")), lambda: f"n{next(conta)}")  # fmt: skip
        self.assertEqual([(x.codice, x.nome, x.livello, x.importo) for x in r[1:]], [
            ("5", "Edile", 0, None), ("6", "Scavi", 1, D("10.01")), ("7", "Edile", 1, D(5)), ("8", "Impianti", 0, D(7)), ("9", "Senza categoria", 0, D(1))])  # fmt: skip
        self.assertEqual(C.calcola(r, G).importo, D("23.01"))


class Sospensione(unittest.TestCase):
    def test_sposta(self):
        att = elenco(a("A", 10, avanzamento=100), a("B", 10, "A", avanzamento=40), a("C", 5, "B"), a("D", 5, "A"), a("E", 3), a("F", 0, "C", cardine=True))
        s = C.sposta_non_finite(att, G, 20)
        r, prima = {x.id: x for x in s.esito.attivita}, {x.id: x for x in C.calcola(att, G).attivita}
        self.assertEqual(giorni(r["A"]), giorni(prima["A"]))
        self.assertEqual((r["B"].inizio, r["B"].durata), (prima["B"].inizio, 30))
        for k in "CDEF":
            self.assertEqual((r[k].inizio - prima[k].inizio).days, 20, k)
        self.assertEqual((s.finite, len(s.righe), s.esito.violati), (1, 5, []))
        nuove = {x.id: x for x in s.attivita}
        self.assertIsNone(nuove["C"].vincolo)  # segue B da sola
        self.assertIsNotNone(nuove["D"].vincolo)  # dopo A, che è finita, serve la data
        self.assertEqual(att[1].durata, 10)  # l'originale non cambia
        with self.assertRaises(CronoprogrammaNonValido):
            C.sposta_non_finite(att, G, 0)


class Economia(unittest.TestCase):
    def setUp(self):
        self.e, _ = calcola(a("G"), a("A", 10, padre_id="G", importo="100"), a("B", 40, "A", padre_id="G", importo="1000"), a("C", None, importo="70"),
                            a("D", 0, "B", cardine=True, importo="30"))  # fmt: skip
        self.att = self.e.attivita

    def test_curva(self):
        x = E.con_importo(self.att)
        self.assertEqual([E.maturato(x, G + timedelta(g)) for g in (-1, 0, 4, 9, 10, 49, 99)], [D(0), D(10), D(50), D(100), D(125), D(1130), D(1130)])
        c = E.curva(self.att)
        self.assertEqual((c[0], c[-1]), ({"data": date(2027, 2, 28), "importo": D(0)}, {"data": date(2027, 4, 19), "importo": D(1130)}))
        self.assertEqual(c[1], {"data": date(2027, 3, 7), "importo": D(70)})
        self.assertEqual((E.esclusi(self.att), E.curva([])), (D(70), []))

    def test_scostamento(self):
        d = G + timedelta(19)  # previsto 100 + 10*25 = 350
        for eseguito, euro, giorni_ in ((D(350), 0, 0), (D(100), -250, -10), (D(225), -125, -5), (D(230), -120, -5), (D(0), -350, -20), (D(475), 125, 5), (D(480), 130, 5),
                                        (D(1130), 780, 30), (D(351), 1, 0)):  # fmt: skip
            s = E.scostamento(self.att, d, eseguito)
            self.assertEqual((s.previsto, s.euro, s.giorni), (D(350), D(euro), giorni_), eseguito)
        s = E.scostamento(self.att, d, D(2000))
        self.assertIsNone(s.giorni)
        self.assertIn("confrontabili", s.messaggio)
        self.assertIsNone(E.scostamento([], d, D(1)))
        self.assertEqual(E.scostamento(self.att, date(2027, 6, 1), D(1130)).giorni, 0)

    def test_ritardo_dopo_una_pausa(self):
        e, _ = calcola(a("A", 10, importo="100"), a("B", 10, ("A", "FI", 30), importo="100"))
        self.assertEqual(E.scostamento(e.attivita, G + timedelta(44), D(100)).giorni, -5)  # nella pausa il programma non chiedeva altro

    def test_serie_sal(self):
        punti, fuori = E.serie_sal([(None, date(2027, 3, 31), 1, D(10)), ("o", date(2027, 4, 30), 1, D(5)), (None, date(2027, 5, 31), 2, D(30)), (None, None, 3, D(9))])
        self.assertEqual(([p["importo"] for p in punti], fuori), ([D(10), D(15), D(35)], 1))

    def test_piano(self):
        p = E.piano(self.att, inizio=G, giorni=30, iva=D(10), anticipazione=D(20), certificati=[{"data": date(2027, 6, 3), "importo": D(7)}])
        self.assertEqual([x["mese"] for x in p], ["2027-03", "2027-04", "2027-05", "2027-06"])
        self.assertEqual(sum(x["lavori"] for x in p), D(1130))
        self.assertEqual(sum(x["pagamento"] for x in p), D(1130))
        self.assertEqual((p[0]["lavori"], p[0]["pagamento"]), (D(625), D(226)))  # marzo: l'anticipazione
        self.assertEqual((p[1]["pagamento"], p[3]["certificato"], p[-1]["cumulato"]), (D(500), D(7), D(1130)))
        self.assertEqual(p[1]["totale"], D(550))
        anni = E.per_anno(p)
        self.assertEqual((anni[0]["anno"], anni[0]["pagamento"], anni[0]["iva"]), (2027, D(1130), D(113)))
        self.assertIsNone(E.per_anno(E.piano(self.att, inizio=G))[0]["iva"])
        self.assertEqual(E.piano([], inizio=G), [])

    def test_centesimi(self):
        e, _ = calcola(a("A", 97, importo="1000.01"), a("B", 211, "A", importo="333.33"))
        p = E.piano(e.attivita, inizio=G, anticipazione=D("17.3"))
        self.assertEqual((sum(x["lavori"] for x in p), sum(x["pagamento"] for x in p)), (D("1333.34"), D("1333.34")))


class File(unittest.TestCase):
    def setUp(self):
        self.conta = itertools.count(1)
        self.nuovo = lambda: f"n{next(self.conta)}"
        self.att = elenco(a("1", nome="Opere"), a("2", 10, padre_id="1", importo="1234.56", avanzamento=50, nome="Scavi & «rinterri»"), a("3", 5, ("2", "II", 3), padre_id="1", importo="10"),
                          a("4", 4, ("1", "FI", -2), vincolo=date(2027, 4, 1)), a("5", 2, "2", vincolo=date(2027, 3, 4), fissa=True), a("6", 0, "4", cardine=True), a("7"))  # fmt: skip

    def uguali(self, letto):
        self.assertEqual(letto.errori, [])
        prima, dopo = C.calcola(self.att, G).attivita, C.calcola(letto.attivita, letto.inizio).attivita
        chi = {x.id: x.codice for x in dopo}
        self.assertEqual([(x.codice, x.nome, x.livello, giorni(x), x.durata, x.importo, x.avanzamento, x.cardine, x.fissa, x.critica) for x in prima],
                         [(x.codice, x.nome, x.livello, giorni(x), x.durata, x.importo, x.avanzamento, x.cardine, x.fissa, x.critica) for x in dopo])  # fmt: skip
        self.assertEqual([[(y.da, y.tipo, y.ritardo) for y in x.predecessori] for x in prima], [[(chi[y.da], y.tipo, y.ritardo) for y in x.predecessori] for x in dopo])

    def test_foglio_andata_e_ritorno(self):
        righe = F.righe_foglio(C.calcola(self.att, G).attivita)
        for formato in ("xlsx", "ods", "csv"):
            b = fogli.scrivi(formato, list(F.COLONNE), righe)
            letto = F.leggi_foglio(*fogli.leggi(b, f"x.{formato}"), self.nuovo)
            self.uguali(letto)

    def test_modello(self):
        letto = F.leggi_foglio(*fogli.leggi(fogli.scrivi("xlsx", list(F.COLONNE), F.ESEMPIO), "x.xlsx"), self.nuovo)
        self.assertEqual((letto.errori, letto.inizio), ([], None))
        e = C.calcola(letto.attivita, G)
        self.assertEqual((len(e.attivita), e.fine), (5, date(2027, 4, 24)))

    def test_foglio_con_errori(self):
        t = ["Attività", "Codice", "Durata (giorni)", "Inizio", "Fine", "Livello", "Predecessori", "Avanzamento %", "Importo"]
        letto = F.leggi_foglio(t, [["A", 1.0, "x", None, None, 1, None, None, None], ["B", "2", 3, None, None, 1, "77", 120, None], ["C", "2", 3, "31/02/2027", None, 1, None, 0, None],
                                   ["D", "2", None, "10/03/2027", "01/03/2027", 1, None, 0, "-5"], ["E", "e", 2, "01/01/0226", None, 1, None, 0, None]], self.nuovo)  # fmt: skip
        testo = " | ".join(letto.errori)
        for pezzo in ("Riga 2", "«77»", "da 0 a 100", "Riga 4", "già di un'altra", "prima dell'inizio", "importo non", "Riga 6"):
            self.assertIn(pezzo, testo)
        for v in ("1e999999", "9" * 20):
            self.assertIn("troppo grande", F.leggi_foglio(["Nome", "Importo"], [["A", v]], self.nuovo).errori[0])
            self.assertIn("troppo grande", F.leggi_foglio(["Nome", "Durata"], [["A", v]], self.nuovo).errori[0])
        self.assertIn("«Attività»", F.leggi_foglio(["x"], [["1"]], self.nuovo).errori[0])
        letto = F.leggi_foglio(["Nome", "Livello", "Inizio", "Fine"], [["A", 3, "01/03/2027", "10/03/2027"], ["B", 2, None, None], [None, 1, None, None]], self.nuovo)
        self.assertEqual([(x.codice, x.livello, x.durata) for x in letto.attivita], [("1", 0, None), ("2", 1, None)])  # A è diventata un gruppo
        self.assertEqual(len([x for x in letto.avvisi if "Livello" in x or "senza il nome" in x]), 2)
        cicli = F.leggi_foglio(["Codice", "Nome", "Durata", "Predecessori"], [["1", "A", 1, "2"], ["2", "B", 1, "1"]], self.nuovo)
        self.assertIn("in tondo", cicli.errori[0])

    def test_mspdi_andata_e_ritorno(self):
        b = F.scrivi_mspdi(self.att, G, "Prova")
        self.assertIn(b"<LinkLag>14400</LinkLag>", b)
        self.assertIn(b"<FixedCost>123456</FixedCost>", b)
        letto = F.leggi_mspdi(b, self.nuovo)
        self.uguali(letto)
        self.assertEqual(letto.nome, "Prova")
        self.assertFalse(any("calendario" in x for x in letto.avvisi), letto.avvisi)

    def test_mspdi_ordine_degli_elementi(self):
        from lxml import etree

        ordine = ["UID", "ID", "Name", "Type", "IsNull", "WBS", "OutlineNumber", "OutlineLevel", "Priority", "Start", "Finish", "Duration", "DurationFormat", "Estimated", "Milestone",
                  "Summary", "Critical", "FixedCost", "PercentComplete", "Cost", "ConstraintType", "CalendarUID", "ConstraintDate", "PredecessorLink"]  # fmt: skip
        for t in etree.fromstring(F.scrivi_mspdi(self.att, G, "x")).iter(f"{{{F.SPAZIO}}}Task"):
            nomi = [ordine.index(etree.QName(x).localname) for x in t]
            self.assertEqual(nomi, sorted(nomi))

    def test_mspdi_di_un_altro_programma(self):
        def t(uid, nome, liv, dal, al, durata, *altro):
            return (f"<Task><UID>{uid}</UID><ID>{uid}</ID><Name>{nome}</Name><OutlineLevel>{liv}</OutlineLevel><Start>{dal}</Start><Finish>{al}</Finish>"
                    f"<Duration>{durata}</Duration>{''.join(altro)}</Task>")  # fmt: skip

        def p(uid, tipo=1, ritardo=0, formato=7):
            return f"<PredecessorLink><PredecessorUID>{uid}</PredecessorUID><Type>{tipo}</Type><LinkLag>{ritardo}</LinkLag><LagFormat>{formato}</LagFormat></PredecessorLink>"

        xml = ('<?xml version="1.0"?><Project xmlns="http://schemas.microsoft.com/project"><Title>Scuola</Title><MinutesPerDay>480</MinutesPerDay><Tasks>'
               + t(0, "Progetto", 0, "2027-03-01T08:00:00", "2027-03-30T17:00:00", "PT99H0M0S")
               + t(1, "Fase", 1, "2027-03-01T08:00:00", "2027-03-15T17:00:00", "PT88H0M0S", "<Summary>1</Summary>")
               + t(2, "Scavi", 2, "2027-03-01T08:00:00", "2027-03-05T17:00:00", "PT40H0M0S", "<PercentComplete>30</PercentComplete><Cost>150050</Cost>")
               + t(3, "Getti", 2, "2027-03-08T08:00:00", "2027-03-12T17:00:00", "PT40H0M0S", p(2))
               + t(4, "Fine fase", 1, "2027-03-12T17:00:00", "2027-03-12T17:00:00", "PT0H0M0S", "<Milestone>1</Milestone>", p(3))
               + t(5, "Prove", 1, "2027-03-17T00:00:00", "2027-03-19T00:00:00", "PT16H0M0S", p(4, 1, 4800), p(3, 0), p(1, 3), p(99))
               + "</Tasks></Project>").encode()  # fmt: skip
        letto = F.leggi_mspdi(xml, self.nuovo)
        self.assertEqual((letto.errori, letto.nome, letto.inizio), ([], "Scuola", G))
        r = {x.nome: x for x in C.calcola(letto.attivita, letto.inizio).attivita}
        self.assertEqual((giorni(r["Scavi"]), r["Scavi"].durata, r["Scavi"].importo, r["Scavi"].avanzamento), ((G, date(2027, 3, 5)), 5, D("1500.50"), D(30)))
        self.assertEqual(giorni(r["Getti"]), (date(2027, 3, 8), date(2027, 3, 12)))  # il fine settimana resta: la data è del file
        self.assertEqual((r["Fine fase"].cardine, r["Fine fase"].inizio, r["Fine fase"].vincolo), (True, date(2027, 3, 12), None))
        self.assertEqual((giorni(r["Prove"]), r["Fase"].gruppo), ((date(2027, 3, 17), date(2027, 3, 18)), True))
        testo = " | ".join(letto.avvisi)
        for pezzo in ("fine-fine", "partono da un gruppo", "non sono nel file", "giorni naturali"):
            self.assertIn(pezzo, testo)

    def test_mspdi_ostile(self):
        for b, pezzo in ((b"ciao", "leggibile"), (b"<a/>", "non è un progetto"), (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1xx", ".mpp"),
                         (b'<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><Project><Title>&e;</Title></Project>', "DTD"),
                         (b" " * (F.MASSIMO_BYTE + 1), "troppo grande")):  # fmt: skip
            with self.assertRaises(CronoprogrammaNonValido) as c:
                F.leggi_mspdi(b, self.nuovo)
            self.assertIn(pezzo, str(c.exception))
        self.assertIn("non contiene attività", F.leggi_mspdi(b"<Project/>", self.nuovo).errori[0])

    def test_pdf(self):
        e = C.calcola([*self.att, *(a(f"x{i}", 40, "4", ordine=100 + i, nome="Attività lunga " * 9) for i in range(90))], G)
        for foglio in ("a3", "a4"):
            b = gantt(e, "Cronoprogramma", [("Contratto", "X")], scadenza=date(2028, 3, 1), oggi=date(2027, 3, 9), note=["n"], intestazione="Azienda USL di Esempio", foglio=foglio)
            self.assertTrue(b.startswith(b"%PDF") and b.count(b"/Type /Page ") >= 2)
        self.assertTrue(gantt(C.calcola([], G), "Vuoto", []).startswith(b"%PDF"))


if __name__ == "__main__":
    unittest.main()
