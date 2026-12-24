"""Lettore e scrittore XPWE (common/contabilita/xpwe.py) su un file inventato.

    /tmp/ve/bin/python -m unittest common.tests.test_contabilita_xpwe
"""

from __future__ import annotations

import io
import unittest
import zipfile
from datetime import date
from decimal import Decimal as D

from common.contabilita import xpwe as X

FILE = """<?mso-application progid="PriMus.Document.XPWE"?><PweDocumento><CopyRight>Copyright ACCA software S.p.A.</CopyRight>
<TipoDocumento>2</TipoDocumento><TipoFormato>XMLPwe</TipoFormato><Versione>5.04</Versione><SourceVersione>x</SourceVersione><SourceNome>PriMus</SourceNome>
<FileNameDocumento>C:\\\\segreto.xpwe</FileNameDocumento><PweDatiGenerali><PweDGProgetto><PweDGDatiGenerali><PercPrezzi>0</PercPrezzi>
<Comune>Comune di Prova
   </Comune><Oggetto>Rifacimento &quot;copertura&quot; &amp; lattonerie</Oggetto><Impresa>
   </Impresa></PweDGDatiGenerali></PweDGProgetto><PweDGCapitoliCategorie><PweDGSuperCapitoli/><PweDGCapitoli>
<DGCapitoliItem ID="1"><DesSintetica>Edilizia</DesSintetica><Codice>E</Codice></DGCapitoliItem></PweDGCapitoli><PweDGSubCapitoli/>
<PweDGSuperCategorie><DGSuperCategorieItem ID="1"><DesSintetica>Lavori</DesSintetica></DGSuperCategorieItem>
<DGSuperCategorieItem ID="7"><DesSintetica>Sicurezza</DesSintetica></DGSuperCategorieItem></PweDGSuperCategorie>
<PweDGCategorie/><PweDGSubCategorie/></PweDGCapitoliCategorie></PweDatiGenerali><PweMisurazioni><PweElencoPrezzi>
<EPItem ID="3"><TipoEP>0</TipoEP><Tariffa>E.01</Tariffa><Articolo/><DesRidotta>Scavo</DesRidotta><DesEstesa>Scavo di fondazione
con mezzi meccanici</DesEstesa><UnMisura>m3</UnMisura><Prezzo1>12.35</Prezzo1><Prezzo2>0</Prezzo2><IDSpCap>0</IDSpCap><IDCap>1</IDCap><IDSbCap>0</IDSbCap>
<Flags>0</Flags><Data>30/12/1899</Data><IncMDO>35</IncMDO><PweEPAnalisi/></EPItem>
<EPItem ID="9"><TipoEP>0</TipoEP><Tariffa>S.01</Tariffa><DesEstesa>Ponteggio</DesEstesa><UnMisura>m2</UnMisura><Prezzo1>1 000.50</Prezzo1>
<Flags>134217728</Flags><Data>01/02/2026</Data></EPItem>
<EPItem ID="10"><Tariffa>P.01</Tariffa><DesEstesa>Maggiorazione</DesEstesa><UnMisura>%</UnMisura><Prezzo1>200</Prezzo1><Flags>0</Flags></EPItem>
</PweElencoPrezzi><PweVociComputo>
<VCItem ID="2"><IDEP>3</IDEP><Quantita>22.63</Quantita><DataMis>05/03/2026</DataMis><Flags>0</Flags><IDSpCat>1</IDSpCat><IDCat>0</IDCat><IDSbCat>0</IDSbCat>
<CodiceWBS/><PweVCMisure><RGItem ID="2"><IDVV>-2</IDVV><Descrizione>nota</Descrizione><Quantita>0.00</Quantita><Flags>0</Flags></RGItem>
<RGItem ID="3"><IDVV>-2</IDVV><Descrizione>scavo</Descrizione><PartiUguali>2*(1+0,5)</PartiUguali><Lunghezza>2.51</Lunghezza><Larghezza>3.25</Larghezza><HPeso/>
<Quantita>24.47</Quantita><Flags>0</Flags></RGItem>
<RGItem ID="4"><IDVV>-2</IDVV><Descrizione>a dedurre</Descrizione><PartiUguali/><Lunghezza>1.84</Lunghezza><Quantita>-1.84</Quantita><Flags>1</Flags></RGItem>
<RGItem ID="5"><IDVV>-2</IDVV><Descrizione>Parziale</Descrizione><Quantita>22.63</Quantita><Flags>2</Flags></RGItem></PweVCMisure></VCItem>
<VCItem ID="40"><IDEP>9</IDEP><Quantita>11.32</Quantita><DataMis>05/04/2026</DataMis><Flags>0</Flags><IDSpCat>7</IDSpCat>
<PweVCMisure><RGItem ID="2"><IDVV>2</IDVV><Descrizione>vedi scavo</Descrizione><PartiUguali>0.5</PartiUguali><Quantita>11.32</Quantita><Flags>32768</Flags></RGItem>
</PweVCMisure></VCItem>
<VCItem ID="4"><IDEP>10</IDEP><Quantita>3</Quantita><DataMis>05/04/2026</DataMis><Flags>0</Flags><PweVCMisure/></VCItem>
</PweVociComputo></PweMisurazioni></PweDocumento>""".encode()


def senza_id(doc: X.DocumentoXpwe):
    elenco = [{**vars(e), "id": 0} for e in doc.elenco]
    voci = []
    for v in doc.voci:
        misure = [{**vars(m), "vedi_voce": doc.voce_computo(m.vedi_voce).numero if m.vedi_voce else None} for m in v.misure]
        voci.append({**vars(v), "id": 0, "voce_id": doc.elenco.index(doc.voce_elenco(v.voce_id)), "misure": misure})
    return doc.tipo, doc.dati_generali, doc.capitoli, doc.categorie, doc.wbs, elenco, voci


class Xpwe(unittest.TestCase):
    def test_lettura(self):
        doc = X.leggi(FILE)
        self.assertEqual((doc.tipo, doc.versione, len(doc.elenco), len(doc.voci)), (X.CONTABILITA, "5.04", 3, 3))
        self.assertEqual(doc.dati_generali["oggetto"], 'Rifacimento "copertura" & lattonerie')
        self.assertNotIn("impresa", doc.dati_generali)
        e = doc.elenco[0]
        self.assertEqual(e.descrizione, "Scavo di fondazione\ncon mezzi meccanici")
        self.assertEqual((e.capitolo, e.manodopera, e.sicurezza, e.data), (("", "Edilizia", ""), D(35), None, None))
        self.assertEqual(doc.elenco[1].prezzo, D("1000.50"))
        v = doc.voci[0]
        self.assertEqual((v.numero, v.data, v.categorie), (1, date(2026, 3, 5), ("Lavori", "", "")))
        self.assertTrue(v.misure[0].commento)
        self.assertEqual((v.misure[1].parti, v.misure[1].parti_testo), (D(3), "2*(1+0,5)"))
        self.assertEqual(v.misure[2].segno, -1)
        self.assertEqual(doc.quantita_misure(v), D("22.63"))  # la riga parziale non si somma
        self.assertEqual(doc.quantita_misure(doc.voci[1]), D("11.32"))  # vedi voce: 22,63 x 0,5
        self.assertTrue(doc.di_sicurezza(doc.voci[1]))
        self.assertEqual([doc.importo(x) for x in doc.voci], [D("279.48"), D("11325.66"), D("6.00")])
        self.assertEqual(doc.totale(), D("11611.14"))
        self.assertEqual(doc.avvisi, [])

    def test_andata_e_ritorno(self):
        doc = X.leggi(FILE)
        scritto = X.scrivi(doc)
        self.assertNotIn(b"segreto", scritto)
        self.assertNotIn(b"IncSIC", scritto)  # un'incidenza che manca non diventa zero
        rifatto = X.leggi(scritto)
        self.assertEqual([v.id for v in rifatto.voci], [1, 2, 3])
        a, b = senza_id(doc), senza_id(rifatto)
        for v in (a, b):  # la descrizione ridotta, se manca, si ricava
            for e in v[5]:
                e["descrizione_ridotta"], e["prezzi"] = "", [p or D(0) for p in e["prezzi"]]
        self.assertEqual(a, b)
        self.assertEqual(rifatto.totale(), doc.totale())
        self.assertEqual(X.scrivi(rifatto), scritto)

    def test_filtrato(self):
        doc = X.leggi(FILE)
        d = X.leggi(X.scrivi(doc.con_voci([doc.voci[1]])))
        self.assertEqual([e.codice for e in d.elenco], ["S.01"])
        self.assertIsNone(d.voci[0].misure[0].vedi_voce)  # la voce richiamata non c'è: resta il numero
        self.assertEqual(d.quantita_misure(d.voci[0]), D("11.32"))
        listino = X.leggi(X.scrivi(doc.con_elenco(doc.elenco[:2])))
        self.assertEqual((listino.tipo, len(listino.elenco), listino.voci), (X.LISTINO, 2, []))

    def test_formule(self):
        for t, atteso in (("28*2", 56), ("13*2+25*2", 76), ("-(2+3)^2/5", -5), ("1 200,5", "1200.5"), ("2x3", 6), ("2--1", 3), (".5", "0.5"), ("[1+2]*2", 6), ("", None)):
            self.assertEqual(X.formula(t), None if atteso is None else D(str(atteso)), t)
        for t in ("1/0", "2+", "(2", "__import__('os')", "9^9^9^9", "abc", "2 3a", "(" * 50 + "1" + ")" * 50, "10^20", "0^-1", "(-2)^0.5"):
            with self.assertRaises(ValueError, msg=t):
                X.formula(t)

    def test_file_non_validi(self):
        bomba = b'<!DOCTYPE a [<!ENTITY x "y">]><PweDocumento>&x;</PweDocumento>'
        for contenuto in (b"", b"ciao", b"<a/>", b"AAMVHFSS....", bomba, bomba.decode().encode("utf-16"), b"PK\x03\x04rotto"):
            with self.assertRaises(X.XpweNonValido):
                X.leggi(contenuto)

    def test_compresso_e_codifiche(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("lavori/contabilità.XPWE", FILE)
        self.assertEqual(X.leggi(b.getvalue()).totale(), D("11611.14"))
        with self.assertRaises(X.XpweNonValido):
            X.leggi(b.getvalue(), massimo=100)
        windows = FILE.decode().replace("Ponteggio", "Perché è così\x02").encode("cp1252")
        self.assertEqual(X.leggi(windows).elenco[1].descrizione, "Perché è così")

    def test_ciclo_di_vedi_voce(self):
        doc = X.leggi(FILE.replace(b"<Quantita>22.63</Quantita><DataMis>", b"<Quantita/><DataMis>").replace(b"<IDVV>-2</IDVV><Descrizione>scavo", b"<IDVV>40</IDVV><Descrizione>scavo")
                      .replace(b"<Quantita>11.32</Quantita><DataMis>", b"<Quantita/><DataMis>"))  # fmt: skip
        self.assertIsNotNone(doc.quantita_misure(doc.voci[0]))  # finisce


if __name__ == "__main__":
    unittest.main()
