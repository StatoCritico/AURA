"""Contabilità, prezzari: lettura dei formati, controlli, analisi di un nuovo prezzo, XPWE (dati inventati).

    python -m unittest common.tests.test_contabilita_prezzari
"""

from __future__ import annotations

import io
import unittest
import zipfile
from decimal import Decimal
from types import SimpleNamespace

from openpyxl import Workbook

from common.contabilita import analisi_prezzi as A
from common.contabilita import prezzari as P
from common.contabilita import prezzari_documenti as D
from common.contabilita import prezzari_lettura as L
from common.contabilita import prezzari_xpwe as E
from common.contabilita import xpwe as X
from common.contabilita.documenti import xlsx

SIX = """<?xml version="1.0" encoding="iso-8859-1" standalone="yes"?>
<Documento xmlns="six.xsd"><intestazione intestazioneId="1" lingua="it" separatore="." valuta="EUR"/>
<gruppo tipo="CATEGORIAELENCOPREZZI" gruppoId="1"><grpDescrizione breve="Capitoli"/>
<grpValore grpValoreId="2" vlrId="1"><vlrDescrizione breve="A01 - SCAVI"/></grpValore>
<grpValore grpValoreId="3" vlrId="1.1"><vlrDescrizione breve="A01.001 - SBANCAMENTI"/></grpValore></gruppo>
<prezzario prezzarioId="1" przId="1" categoriaPrezzario="EPU">
<unitaDiMisura unitaDiMisuraId="705" udmId="m³" simbolo="m³"/><unitaDiMisura unitaDiMisuraId="706" udmId="paio" simbolo="pai"/>
<listaQuotazione listaQuotazioneId="736" lqtId="1"><lqtDescrizione breve="prezzo 1"/></listaQuotazione>
<listaQuotazione listaQuotazioneId="737" lqtId="2"><lqtDescrizione breve="isole"/></listaQuotazione>
<przDescrizione breve="Prezzario di prova 2026"/><przGruppo gruppoId="1"/>
<prodotto prodottoId="1" titolo="true"><prdDescrizione breve="A01 - SCAVI" estesa="SCAVI"/><prdGrpValore grpValoreId="2"/></prodotto>
<prodotto prodottoId="2" prdId="A01.001.005" voce="true" titolo="true"><prdDescrizione breve="Scavo di..." estesa="Scavo di sbancamento con mezzi meccanici:"/>
<incidenzaManodopera/><prdGrpValore grpValoreId="3"/></prodotto>
<prodotto prodottoId="3" prdId="A01.001.005.a" unitaDiMisuraId="705"><prdDescrizione breve="in roccia" estesa="in roccia"/>
<incidenzaManodopera>35</incidenzaManodopera><prdGrpValore grpValoreId="3"/>
<prdQuotazione valore="5.47" validita="2025-01-01T00:00:00" listaQuotazioneId="736"/><prdQuotazione valore="6.10" listaQuotazioneId="737"/></prodotto>
<prodotto prodottoId="4" prdId="A01.001.010" unitaDiMisuraId="706"><prdDescrizione breve="Guanti" estesa="Guanti da lavoro"/></prodotto>
</prezzario></Documento>""".encode("iso-8859-1")


def foglio(*righe, titolo: str = "Elenco") -> bytes:
    wb = Workbook()
    wb.active.title = titolo
    for r in righe:
        wb.active.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def voce(codice: str, prezzo: str | None, um: str = "m", descrizione: str = "Tubazione in rame isolata per impianti", **k):
    return SimpleNamespace(**{"id": 1, "codice": codice, "chiave": L.chiave(codice), "articolo": None, "descrizione": descrizione, "descrizione_ridotta": None,
                              "um": um, "prezzo": Decimal(prezzo) if prezzo else None, "altri_prezzi": None, "manodopera": None, "sicurezza": None,
                              "materiali": None, "attrezzature": None, "capitolo": None, "analisi": None, **k})  # fmt: skip


class Lettura(unittest.TestCase):
    def test_six(self):
        p = L.leggi(SIX, "prezzario.xml")
        self.assertEqual((p.titolo, len(p.voci)), ("Prezzario di prova 2026", 2))
        a, b = p.voci
        self.assertEqual((a.codice, a.um, a.prezzo, a.manodopera), ("A01.001.005.a", "m³", Decimal("5.47"), Decimal(35)))
        self.assertEqual(a.descrizione, "Scavo di sbancamento con mezzi meccanici:\nin roccia")
        self.assertEqual(a.descrizione_ridotta, "in roccia")
        self.assertEqual(a.altri_prezzi, {"isole": "6.10000"})
        self.assertEqual(a.capitolo, "A01 - SCAVI > A01.001 - SBANCAMENTI")
        self.assertIsNone(b.prezzo)  # mai zero al posto di un prezzo che manca
        self.assertEqual((b.um, [x["tipo"] for x in p.problemi]), ("paio", ["senza_prezzo"]))

    def test_excel_con_capitoli_e_frazioni(self):
        p = L.leggi(foglio(
            ["Elenco prezzi"], [], ["Codice", "Descrizione", "U.M.", "Prezzo €", "% manodopera"],
            ["A01", "SCAVI"], ["A01.001.005", "Scavo di sbancamento:"], ["A01.001.005.a", "in terra", "mc", 4.5, 0.35], ["A01.001.005.b", "in roccia", "mc", 9, 0.4],
            ["A01.001.005.a", "in terra", "mc", 5, 0.35], ["A01.002", "Rinterro", "mc", None, None],
        ), "e.xlsx")  # fmt: skip
        self.assertEqual([v.codice for v in p.voci], ["A01.001.005.a", "A01.001.005.b", "A01.002"])
        self.assertEqual((p.voci[0].prezzo, p.voci[0].manodopera, p.scala), (Decimal("4.5"), Decimal(35), "frazione"))
        self.assertEqual((p.voci[0].descrizione, p.voci[0].capitolo), ("Scavo di sbancamento:\nin terra", "SCAVI"))
        self.assertEqual({x["tipo"] for x in p.problemi}, {"doppio", "senza_prezzo"})
        ultima = L.leggi(foglio(["Codice", "Descrizione", "Prezzo"], ["X.1", "uno", 1], ["X.1", "due", 2]), "e.xlsx", doppi="ultima")
        self.assertEqual([(v.descrizione, v.prezzo) for v in ultima.voci], [("due", Decimal(2))])

    def test_excel_con_piu_tabelle_e_manodopera_sul_prezzo(self):
        testa = ["CODICE", "DESCRIZIONE", "UM", "PREZZO", "MDO SENZA 27,60%", "MDO", "NOLI", "MT"]
        p = L.leggi(foglio(["INDICE"], *[["", f"avvertenza {i}"] for i in range(100)], testa, ["A.1", "Prima", "m", 10, 35.27, 45, 55, 0],
                           ["CODICE", "DESCRIZIONE", "UM", "PREZZO", "MT"], ["B.1", "Seconda", "m", 540.1037542648661, 12],
                           *[[f"C.{i}", "Altra", "m", i + 0.5, None] for i in range(9)]), "e.xlsx")  # fmt: skip
        self.assertEqual((p.voci[0].manodopera, p.voci[0].attrezzature), (Decimal("35.27"), None))
        self.assertEqual((len(p.voci), p.voci[1].prezzo), (11, Decimal("540.10")))
        self.assertTrue(any("quota del prezzo" in a for a in p.avvisi) and any("arrotondati" in a for a in p.avvisi))

    def test_abbinamento_corretto_dall_utente(self):
        f = foglio(["Rif", "Testo lungo", "Netto", "Listino"], ["K1", "Cavo", 3, 4])
        p = L.leggi(f, "e.xlsx", {"Rif": "codice", "Testo lungo": "descrizione", "Netto": "prezzo", "Listino": "altro_prezzo"})
        self.assertEqual((p.voci[0].codice, p.voci[0].prezzo, p.voci[0].altri_prezzi), ("K1", Decimal(3), {"Listino": "4"}))
        with self.assertRaisesRegex(L.PrezzarioNonValido, "abbinato a 2 colonne"):
            L.leggi(f, "e.xlsx", {"Rif": "codice", "Testo lungo": "descrizione", "Netto": "prezzo", "Listino": "prezzo"})

    def test_csv(self):
        p = L.leggi("Codice;Descrizione;UM;Prezzo;Manodopera\n1.100;Tubo;m;1.234,50;35\n1.200;=1+1;m;2;150\n".encode("cp1252"), "e.csv")
        self.assertEqual([(v.codice, v.prezzo) for v in p.voci], [("1.100", Decimal("1234.50")), ("1.200", Decimal(2))])
        self.assertIsNone(p.voci[1].manodopera)  # 150 non è una percentuale
        self.assertEqual([x["tipo"] for x in p.problemi], ["incidenza"])

    def test_xml_generico(self):
        righe = "".join(f'<Articolo codice="R.{i}"><descrizione>Voce {i}</descrizione><unitaMisura>m</unitaMisura><prezzo>{i}.50</prezzo></Articolo>' for i in range(1, 6))
        p = L.leggi(f'<Prezzario><Capitolo nome="Opere">{righe}</Capitolo></Prezzario>'.encode(), "e.xml")
        self.assertEqual((len(p.voci), p.voci[0].codice, p.voci[0].prezzo, p.voci[0].um), (5, "R.1", Decimal("1.50"), "m"))

    def test_file_rifiutati(self):
        zip_ = io.BytesIO()
        with zipfile.ZipFile(zip_, "w") as z:
            z.writestr("a.csv", "x")
            z.writestr("b.csv", "x")
        for contenuto, nome in ((b"", "a.csv"), (b"%PDF", "a.pdf"), (b"ciao", "a.xlsx"), (zip_.getvalue(), "a.zip"), (b"<a><b/></a>", "a.xml"),
                                (b'<!DOCTYPE x [<!ENTITY a "b">]><Documento/>', "a.xml"), (b"PK\x03\x04rotto", "a.xlsx")):  # fmt: skip
            with self.subTest(nome=nome, contenuto=contenuto[:10]), self.assertRaises(L.PrezzarioNonValido):
                L.leggi(contenuto, nome)

    def test_chiave_e_unita(self):
        for codice, attesa in (("RER26-B01.016.015", "b01.016.015"), ("TOS25_01.A03.001", "01.a03.001"), ("NP 24-01", "np24-01"), ("A01.001.005.a", "a01.001.005.a")):
            self.assertEqual(L.chiave(codice), attesa)
        self.assertEqual(L.um_confronto("mq"), L.um_confronto("m²"))
        self.assertEqual(L.um_confronto("cad."), L.um_confronto("n."))
        self.assertNotEqual(L.um_confronto("m2"), L.um_confronto("m3"))


class Analisi(unittest.TestCase):
    def test_passaggi(self):
        c = A.calcola([A.Riga("manodopera", "Operaio", "h", Decimal("0.5"), Decimal("38.90")), A.Riga("materiali", "Tubo", "m", Decimal("1.05"), Decimal("20"))],
                      Decimal(16), Decimal(10))  # fmt: skip
        self.assertEqual((c["costo"], c["spese"], c["utile"]), (Decimal("40.45"), Decimal("6.472"), Decimal("4.6922")))
        self.assertEqual((c["prezzo"], c["arrotondamento"]), (Decimal("51.61"), Decimal("-0.0042")))
        self.assertEqual((c["manodopera"], c["manodopera_su_costo"], c["avvisi"]), (Decimal("37.686"), Decimal("48.084"), []))

    def test_sicurezza_e_dati_mancanti(self):
        r = [A.Riga("noli", "Transenna", "gg", Decimal(1), Decimal(100))]
        self.assertEqual(A.calcola(r, Decimal(15), None, sicurezza=True)["prezzo"], Decimal("115.00"))
        with self.assertRaisesRegex(A.AnalisiNonValida, "spese generali"):
            A.calcola(r, None, Decimal(10))
        self.assertTrue(A.calcola(r, Decimal(20), Decimal(10))["avvisi"])


class Xpwe(unittest.TestCase):
    def documento(self) -> X.DocumentoXpwe:
        e = [X.VoceElenco(1, "RER25-A.1", descrizione="Tubazione in rame isolata per impianti", um="m", prezzi=[Decimal(10), None, None, None, None]),
             X.VoceElenco(2, "A.2", descrizione="Pompa", um="cad", prezzi=[Decimal(100), None, None, None, None]),
             X.VoceElenco(3, "NP.01", descrizione="Voce speciale", um="cad", prezzi=[Decimal(7), None, None, None, None])]  # fmt: skip
        return X.DocumentoXpwe(elenco=e, voci=[X.VoceComputo(1, 1, Decimal("2.5"), numero=1), X.VoceComputo(2, 2, Decimal(1), numero=2), X.VoceComputo(3, 3, Decimal(3), numero=3)])

    def test_esame_e_aggiornamento(self):
        doc = self.documento()
        righe = E.esamina(doc, P.indicizza([voce("RER26-A.1", "11", id=5), voce("A.2", "120", "m", "Pompa", id=6)]))
        self.assertEqual([(r.stato, r.um_diversa, r.differenza) for r in righe], [(E.DIVERSO, False, Decimal("2.50")), (E.DIVERSO, True, None), (E.ASSENTE, False, None)])
        r = E.riepilogo(doc, righe)
        self.assertEqual((r["totale"], r["totale_aggiornato"], r["importo_assenti"]), ("146.00", "148.50", "21.00"))
        a = E.aggiorna(doc, righe, {}, codici_nuovi=True)  # l'unità di misura diversa non si tocca senza una scelta
        self.assertEqual((a.prezzi, a.codici, a.totale_prima, a.totale_dopo), (1, 1, Decimal("146.00"), Decimal("148.50")))
        self.assertEqual([(e.codice, e.prezzo) for e in X.leggi(a.contenuto).elenco], [("RER26-A.1", Decimal(11)), ("A.2", Decimal(100)), ("NP.01", Decimal(7))])
        self.assertEqual(doc.elenco[0].prezzo, Decimal(10))  # l'originale resta com'è
        self.assertEqual(E.aggiorna(doc, righe, {1: False, 2: True}).totale_dopo, Decimal("166.00"))
        self.assertEqual([v.codice for v in E.voci_assenti(righe)], ["NP.01"])
        self.assertTrue(xlsx(*D.rapporto(righe, r, "c.xpwe", SimpleNamespace(nome="P"), "Ente")).startswith(b"PK"))

    def test_andata_e_ritorno(self):
        analisi = {"spese_percento": "15", "utile_percento": "10", "righe": [{"tipo": "materiali", "descrizione": "Tubo", "um": "m", "quantita": "1", "prezzo": "2"}]}
        voci = [voce("A.1", "1.23456", manodopera=Decimal("35.5"), capitolo="Opere > Impianti > Tubi > Rame"), voce("NP.1", "2.53", analisi=analisi, capitolo="Nuovi"),
                voce("S.1", None, sicurezza=Decimal(100))]  # fmt: skip
        doc = X.leggi(E.esporta(voci, "Elenco"))
        self.assertEqual((doc.tipo, doc.avvisi), (X.LISTINO, []))
        self.assertEqual(doc.elenco[1].analisi["dati"]["Spese"], "15")
        self.assertTrue(doc.elenco[2].di_sicurezza)
        p = L.da_xpwe(doc)
        for a, b in zip(voci, p.voci, strict=True):
            self.assertEqual((a.codice, a.descrizione, a.um, a.prezzo, a.manodopera, a.capitolo), (b.codice, b.descrizione, b.um, b.prezzo, b.manodopera, b.capitolo))
        for nome, contenuto in (("e.csv", D.voci_csv(voci)), ("e.xlsx", D.voci_xlsx(voci))):
            q = L.leggi(contenuto, nome)
            self.assertEqual([(v.codice, v.prezzo, v.manodopera) for v in q.voci], [(v.codice, v.prezzo, v.manodopera) for v in voci], nome)


if __name__ == "__main__":
    unittest.main()
