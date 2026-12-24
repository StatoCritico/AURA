"""Contabilità, prezzari regionali: lettori dedicati, difese contro i prezzi sbagliati, più file insieme (dati inventati).

    python -m unittest common.tests.test_contabilita_prezzari_formati
"""

from __future__ import annotations

import io
import unittest
import zipfile
from decimal import Decimal as D

from openpyxl import Workbook

from common.contabilita import prezzari_formati as F
from common.contabilita import prezzari_lettura as L

VOCE_DETTAGLIO = ('<EASY:vocedettaglio ordine="1" codice="XYZ26_AT.01.{n}" tipo="AT" udm="h" quantita="0.1" prezzo="50.00" importo="5.00">'
                  "<EASY:descrizione><![CDATA[Nolo]]></EASY:descrizione></EASY:vocedettaglio>")  # fmt: skip


def easy(articoli: str, regione: str = "Prova") -> bytes:
    return (f'<?xml version="1.0" encoding="UTF-8"?><EASY:Prezzario xmlns:EASY="https://esempio.invalid/prezzario.xsd"><EASY:intestazione autore="Regione {regione}">'
            f'<EASY:dettaglio anno="2026" versione="0" area="Ambito Regionale"/></EASY:intestazione><EASY:Contenuto>{articoli}</EASY:Contenuto></EASY:Prezzario>').encode()  # fmt: skip


def articolo(codice: str, prezzo: str, dopo: str = "", um: str = "m³", livelli: tuple[str, ...] = ("Opere civili", "SCAVI", "Scavo di prova:", "in roccia"), breve: str = "") -> str:
    testi = "".join(f'<EASY:livello{i} descrizionebreve="{breve or t[:20]}"><![CDATA[{t}]]></EASY:livello{i}>' for i, t in enumerate(livelli, 1))
    return f'<EASY:Articolo cam="0" codice="{codice}">{testi}<EASY:um><![CDATA[{um}]]></EASY:um>{prezzo}{dopo}</EASY:Articolo>'


def analisi(costo: str, prezzo: str, percento: str, euro: str) -> str:
    return ("<EASY:Analisi>" + "".join(VOCE_DETTAGLIO.format(n=n) for n in range(3)) + f'<EASY:totaleparziale valore="{costo}"/><EASY:prezzo valore="{prezzo}"/>'
            f'<EASY:incidenzamanodopera percentuale="{percento}" valore="{euro}"/><EASY:incidenzasicurezza percentuale="0.25"/></EASY:Analisi>')  # fmt: skip


def netto(costo: str, spese: str, utile: str) -> str:
    return f"<EASY:prezzosenzasgutil>{costo}</EASY:prezzosenzasgutil><EASY:spesegenerali>{spese}</EASY:spesegenerali><EASY:utilidiimpresa>{utile}</EASY:utilidiimpresa>"


def prezzo(v: str) -> str:
    return f"<EASY:prezzo>{v}</EASY:prezzo>"


def foglio(*righe, formati: dict[int, str] | None = None) -> bytes:
    wb = Workbook()
    for r in righe:
        wb.active.append(r)
    for riga in wb.active.iter_rows(min_row=2):
        for i, f in (formati or {}).items():
            if i < len(riga):
                riga[i].number_format = f
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def archivio(**file: bytes) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, contenuto in file.items():
            z.writestr(nome.replace("__", "."), contenuto)
    return b.getvalue()


class Easy(unittest.TestCase):
    def test_articoli_e_non_risorse(self):
        p = L.leggi(easy(articolo("XYZ26_01.A.001", prezzo("12.76"), analisi("10.00", "12.76", "40.00", "5.10"))
                         + articolo("XYZ26_01.A.002", prezzo("36.90"), netto("29.00", "4.64", "3.26"), um="a c")), "p.xml")  # fmt: skip
        self.assertEqual((p.formato, p.titolo, p.incerto, p.problemi), ("XML EASY", "Prezzario Regione Prova 2026 (Ambito Regionale)", False, []))
        self.assertEqual([(v.codice, v.prezzo, v.um) for v in p.voci], [("XYZ26_01.A.001", D("12.76"), "m³"), ("XYZ26_01.A.002", D("36.9"), "a corpo")])
        v = p.voci[0]
        self.assertEqual((v.descrizione, v.descrizione_ridotta, v.capitolo), ("Scavo di prova:\nin roccia", "in roccia", "Opere civili > SCAVI"))
        self.assertEqual((v.manodopera, v.sicurezza), (D(40), D("0.25")))

    def test_manodopera_sul_costo_riportata_al_prezzo(self):
        p = L.leggi(easy(articolo("X.1", prezzo("12.76"), analisi("10.00", "12.76", "50.00", "5.00"))), "p.xml")
        self.assertEqual(p.voci[0].manodopera, D("39.185"))
        self.assertIn("quota del costo", " ".join(p.avvisi))

    def test_virgole_vietati_mancanti_e_aumenti(self):
        c = easy(articolo("X.1", prezzo("2.663,06"), netto("2086.99", "333.92", "242.15"), breve="tubo da 6&#22;") + articolo("X.2", prezzo("0,00"))
                 + articolo("X.3", "<EASY:percentuale>63.80</EASY:percentuale>", "<EASY:spesegenerali>8.00</EASY:spesegenerali><EASY:utilidiimpresa>5.80</EASY:utilidiimpresa>", um="%"))  # fmt: skip
        p = L.leggi(c, "p.xml")
        self.assertEqual([v.prezzo for v in p.voci], [D("2663.06"), None, D(50)])
        self.assertEqual(p.voci[0].capitolo, 'tubo da 6"')
        self.assertIn("caratteri vietati", " ".join(p.avvisi))

    def test_prezzo_che_non_torna(self):
        p = L.leggi(easy("".join(articolo(f"X.{i}", prezzo("29.00"), netto("29.00", "4.64", "3.26")) for i in range(6))), "p.xml")
        self.assertTrue(p.incerto)
        self.assertEqual({x["tipo"] for x in p.problemi}, {"verifica"})

    def test_schede(self):
        p = L.leggi(easy(articolo("X.1", prezzo("1.00"), livelli=("Ambito: EDILIZIA", "Oggetto: SCAVO\nEscluso: tributi", "Tipo: A MANO", "Compreso: carico"))), "p.xml")
        self.assertEqual(p.voci[0].descrizione, "Oggetto: SCAVO\nEscluso: tributi\nTipo: A MANO\nCompreso: carico")

    def test_dtd(self):
        with self.assertRaises(L.PrezzarioNonValido):
            L.leggi(easy(articolo("X.1", prezzo("1"))).replace(b"<EASY:Prezzario ", b'<!DOCTYPE x [<!ENTITY a "b">]><EASY:Prezzario ', 1), "p.xml")


class AltriXml(unittest.TestCase):
    def test_lombardia(self):
        voce = """<voci><riferimenti_voce><anno>2026</anno></riferimenti_voce><dettaglio_voce codice_voce="QQQ.OC.{n}" prezzo_voce="{p}" unita_misura_voce="1 cad"
          importo_senza_sgui_voce="100.00" rapporto_RU_voce="12.50"><declaratoria_voce>Maniglione {n}</declaratoria_voce><risorse>
          <risorsaDTOList codifica_risorsa="QQQ.RM.1" udm_risorsa="1 cad" prezzo_risorsa="80.00" importo_risorsa="80.00" tipologia_risorsa="RISORSA MATERIALE"/>
          <risorsaDTOList codifica_risorsa="QQQ.RU.1" udm_risorsa="1 h" prezzo_risorsa="20.00" importo_risorsa="16.00" tipologia_risorsa="RISORSA UMANA"/></risorse>
          <descr_liv_1>OPERA</descr_liv_1><descr_liv_2>EDILIZIA</descr_liv_2></dettaglio_voce></voci>"""
        p = L.leggi(f"<report><voci>{voce.format(n=1, p='128.00')}{voce.format(n=2, p='127.60')}</voci></report>".encode(), "p.xml")
        self.assertEqual([(v.codice, v.prezzo, v.um, v.manodopera, v.capitolo) for v in p.voci],
                         [("QQQ.OC.1", D(128), "cad", D("12.5"), "OPERA > EDILIZIA"), ("QQQ.OC.2", D("127.6"), "cad", D("12.5"), "OPERA > EDILIZIA")])  # fmt: skip

    def test_veneto(self):
        c = """<prezzario cod="2026" desc="Prezzario 2026"><settore cod="Z-01" desc="OPERE EDILI"><capitolo cod="Z-01.02" desc="SCAVI"><paragrafo cod="Z-01.02.01"><sint>TUBO</sint>
        <estesa>Tubo in opera, compresi i pezzi speciali</estesa><prezzi><prezzo cod="Z-01.02.01.a" umi="m" val="3.64" man="59.07">TUBO d=1/2&amp;quot; d=1/2&amp;quot;</prezzo>
        <prezzo cod="Z-01.02.01.b" umi="m" val="0" man="0">TUBO</prezzo></prezzi></paragrafo></capitolo></settore></prezzario>"""
        a, b = L.leggi(c.encode(), "p.xml").voci
        self.assertEqual((a.descrizione, a.prezzo, a.manodopera, a.capitolo), ('Tubo in opera, compresi i pezzi speciali\nd=1/2"', D("3.64"), D("59.07"), "OPERE EDILI > SCAVI"))
        self.assertEqual((b.descrizione, b.manodopera), ("Tubo in opera, compresi i pezzi speciali", None))

    def test_basilicata(self):
        sotto = "".join(f"<Sottovoce><codice>0{i}</codice><descrizione>{t}</descrizione><unitaMisura><codice>ora</codice></unitaMisura><prezzo>{i}.50</prezzo>"
                        "<manodopera>60.12</manodopera></Sottovoce>" for i, t in ((1, "ad alta densità"), (2, "vedi voce")))  # fmt: skip
        c = f"""<?xml version="1.0" encoding="UTF-8"?><Prezzario><anno>2026</anno><capitoli><Capitolo><codice>A</codice><descrizione>NOLI</descrizione><categorie><Categoria><codice>01</codice>
        <descrizione>MEZZI</descrizione><voci><Voce><codice>001</codice><descrizione>Veicolo:</descrizione><sottovoci>{sotto}</sottovoci></Voce></voci></Categoria></categorie></Capitolo></capitoli></Prezzario>"""
        p = L.leggi(c.encode().decode("cp850").encode("utf-16"), "p.xml")  # come il file pubblicato: accenti guasti, codifica dichiarata male
        self.assertEqual([(v.codice, v.prezzo, v.descrizione, v.um) for v in p.voci],
                         [("A.01.001.01", D("1.5"), "Veicolo:\nad alta densità", "ora"), ("A.01.001.02", D("2.5"), "Veicolo:", "ora")])  # fmt: skip

    def test_six_listino_netto_sicurezza_e_titoli(self):
        c = """<Documento xmlns="six.xsd"><prezzario prezzarioId="1"><unitaDiMisura unitaDiMisuraId="1" udmId="m" simbolo="m"/>
        <listaQuotazione listaQuotazioneId="2"><lqtDescrizione lingua="de" breve="Netto"/><lqtDescrizione lingua="it" breve="Prezzi netti"/></listaQuotazione>
        <listaQuotazione listaQuotazioneId="1"><lqtDescrizione lingua="it" breve="Prezzi base"/></listaQuotazione>
        <prodotto prdId="A" titolo="true"><prdDescrizione breve="TUBI"/></prodotto>
        <prodotto prdId="A.1" unitaDiMisuraId="1" onereSicurezza="2.5603852863847458"><prdDescrizione lingua="de" breve="Rohr"/><prdDescrizione lingua="it" breve="Tubo"/>
        <prdQuotazione valore="38.70" listaQuotazioneId="2"/><prdQuotazione valore="48.96" listaQuotazioneId="1"/></prodotto>
        <prodotto prdId="A.2" unitaDiMisuraId="1"><prdDescrizione lingua="it" breve="Curva"/><prdQuotazione valore="5.00" listaQuotazioneId="2"/></prodotto></prezzario></Documento>"""
        a, b = L.leggi(c.encode(), "p.xml").voci
        self.assertEqual((a.descrizione, a.prezzo, a.altri_prezzi, a.sicurezza, a.capitolo), ("Tubo", D("48.96"), {"Prezzi netti": "38.70000"}, D("2.56"), "TUBI"))
        self.assertIsNone(b.prezzo)  # il prezzo netto non prende il posto di quello che manca


class DifesaGenerale(unittest.TestCase):
    def test_voci_annidate_rifiutate(self):
        voce = '<Voce codice="V.{n}" prezzo="{n}0"><descrizione>Voce {n}</descrizione>{dentro}</Voce>'
        for dentro in ('<Riga codice="R.1" prezzo="3"><descrizione>x</descrizione></Riga>' * 2, '<Risorse><r cod="1"/></Risorse>'):
            c = "<Elenco>" + "".join(voce.format(n=n, dentro=dentro) for n in range(1, 5)) + "</Elenco>"
            with self.subTest(dentro=dentro[:10]), self.assertRaisesRegex(L.PrezzarioNonValido, "analisi o voci annidate"):
                L.leggi(c.encode(), "p.xml")

    def test_due_elenchi_da_confermare(self):
        c = "<Dati>" + "".join(f'<Opera codice="O.{n}" prezzo="{n}" descrizione="Opera {n}"/>' for n in range(1, 9)) + "".join(
            f'<Materiale codice="M.{n}" prezzo="{n}" descrizione="Materiale {n}"/>' for n in range(1, 4)) + "</Dati>"  # fmt: skip
        p = L.leggi(c.encode(), "p.xml")
        self.assertTrue(p.incerto)
        self.assertEqual(len(p.voci), 8)

    def test_codice_incompleto(self):
        c = "<Dati>" + "".join(f'<Opera codice="0{n % 3}" prezzo="{n}" descrizione="Opera {n}"/>' for n in range(1, 30)) + "</Dati>"
        self.assertTrue(L.leggi(c.encode(), "p.xml").incerto)

    def test_titoli_ignoti_e_due_prezzi(self):
        self.assertTrue(L.leggi(foglio(["Rif", "Testo", "Netto"], *([f"K{i}", "Cavo unipolare flessibile", i] for i in range(1, 9))), "e.xlsx").incerto)
        f = foglio(["Codice", "Descrizione", "Prezzo A", "Prezzo B"], ["K.1", "Cavo", 3, 4])
        self.assertTrue(L.leggi(f, "e.xlsx").incerto)
        self.assertFalse(L.leggi(f, "e.xlsx", {"Codice": "codice", "Descrizione": "descrizione", "Prezzo B": "prezzo"}).incerto)

    def test_solo_analisi(self):
        with self.assertRaises(L.SoloAnalisi):
            L.leggi(foglio(["Analisi", "Descrizione", "Codice dettaglio", "Unità di misura", "Quantità", "Prezzo unitario"], ["A.1", "x", "R.1", "h", 1, 2]), "a.xlsx")

    def test_colonna_con_punti_e_virgole(self):
        leggi, _ = L._lettore_numeri(["217.67", "2.663,07"])
        self.assertEqual((leggi("217.67"), leggi("2.663,07")), (D("217.67"), D("2663.07")))
        with self.assertRaises(ValueError):
            leggi("1.234")


TESTA = ["Codice completo", "Tipologia / Famiglia", "Capitolo", "Voce", "Articolo", "Unità di misura", "Prezzo senza S. G. e U. I.", "Prezzo", "Incidenza Manodopera", "Manodopera"]


class Tabelle(unittest.TestCase):
    def test_voce_e_articolo_con_prezzo_senza_spese(self):
        p = L.leggi(foglio(TESTA, ["Z26_1.001", "Opere", "SCAVI", "Scavo:", "in roccia", "m³", 5.1486, 6.5696, 0.2818, 1.4507],
                           ["Z26_1.002", "Opere", "SCAVI", "Scavo:", "..", "m³", 10, 12.76, 0.5, 5], ["Z26_1.003", "Prezzo da definire", "SCAVI", "si rimanda al codice", "..", "m³", None, None],
                           formati={6: "#,##0.00 €", 7: "#,##0.00 €", 8: "0.00%", 9: "#,##0.00 €"}), "e.xlsx")  # fmt: skip
        self.assertFalse(p.incerto)
        self.assertEqual([(v.prezzo, v.descrizione, v.capitolo) for v in p.voci][:2], [(D("6.57"), "Scavo:\nin roccia", "Opere > SCAVI"), (D("12.76"), "Scavo:", "Opere > SCAVI")])
        self.assertEqual((p.voci[0].manodopera, p.voci[1].manodopera), (D("22.085"), D("39.185")))  # quota del costo riportata al prezzo
        self.assertEqual((len(p.voci), p.voci[2].prezzo), (3, None))  # la riga con «Prezzo» nel testo resta una riga di dati

    def test_csv_con_la_barra(self):
        testa = "Codice|CAM|Capitolo|Voce|Articolo|Unità di misura|Prezzo senza S. G.|Prezzo|Incidenza Manodopera sul totale|Manodopera"
        riga = '"Z27_01.001"|""|"Oggetto: SCAVO; x Compreso: ponti | carico"|"Tipo: A MANO"|"Uso: vario"|"m³"|"11.44612"|"14.60525"|"41,21"|"6.01860"'
        v = L.leggi(f"{testa}\n{riga}\n".encode(), "e.csv").voci[0]
        self.assertEqual((v.prezzo, v.manodopera, v.capitolo), (D("14.60525"), D("41.21"), "SCAVO; x"))
        self.assertTrue(v.descrizione.startswith("Oggetto: SCAVO; x Compreso"))

    def test_codice_e_prezzo_su_righe_diverse(self):
        righe = [["Codice", "DESCRIZIONE", "U.m.", 2026, "% MdO 2026"], ["S08", "CALCESTRUZZI"], ["S08.A00", "Calcestruzzo"], [None, "Calcestruzzo per opere armate, " + "a prestazione garantita " * 4]]
        for i in range(1, 9):
            righe += [[f"S08.A00.00{i}", f"classe {i}"], [None, f"esposizione {i}", "€/m³", 100 + i + 0.0041, 0.05], []]
        p = L.leggi(foglio(*righe, formati={3: "0.00", 4: "0.0%"}), "e.xlsx")
        v = p.voci[0]
        self.assertEqual((len(p.voci), v.codice, v.prezzo, v.um, v.manodopera, v.capitolo), (8, "S08.A00.001", D(101), "m³", D(5), "CALCESTRUZZI"))
        self.assertTrue(v.descrizione.startswith("Calcestruzzo per opere") and v.descrizione.endswith("classe 1\nesposizione 1"))

    def test_quote_di_costo_con_totali(self):
        p = L.leggi(foglio(["codice_z2026", "tipologia", "codice_capitolo", "capitolo", "voce", "articolo", "um", "rilev_prezzo", "TOTALE_RU", "INCIDENZA_RU", "TOTALE_PARZIALE", "TOTALE_GENERALE"],
                           ["Z/01.001", "EDILIZIA", "01", "SCAVI", "Scavo", "in terra", "m³", "Analisi", 4.04, 59.26, 6.82, 8.63],
                           ["Z/01.002", "EDILIZIA", "01", "SCAVI", "Trasporto", "vedi voce", "m³", "Prezzo a corpo", 0, 0, None, 1.19]), "e.xlsx")  # fmt: skip
        a, b = p.voci
        self.assertEqual((a.prezzo, a.manodopera, a.capitolo, b.prezzo, b.manodopera, b.descrizione), (D("8.63"), D("46.831"), "EDILIZIA > SCAVI", D("1.19"), None, "Trasporto"))

    def test_tariffa_per_parti(self):
        righe = [";1;INDAGINI;;", ";;;;", "A;1.01.;SONDAGGI;;", ";;;;", "A;1.01.2.;Installazione. Per ogni punto:;;", "A;1.01.2.a.;fino a 300 m;cad;€ 1 263,12", "A;1.01.2.b.;oltre;mc;18%",
                 ";;;;", "A;1.01.3.;Iniezioni eseguite così:;;", ";;a) pulizia;;", ";;compresi i materiali;dmc;€ 61,33", ";;;;", ";;senza nulla sopra;m;€ 9,00", ";;;;", "A;1.01.4;Tubo;m;€ 10,72",
                 *(f"A;1.02.{i};Voce {i};m;€ {i},00" for i in range(1, 9))]  # fmt: skip
        p = L.leggi("\r\n".join(righe).encode("cp1252"), "PARTE A.csv")
        self.assertEqual([(v.codice, v.prezzo, v.um) for v in p.voci[:4]],
                         [("A 1.01.2.a", D("1263.12"), "cad"), ("A 1.01.2.b", D(18), "%"), ("A 1.01.3", D("61.33"), "dmc"), ("A 1.01.4", D("10.72"), "m")])  # fmt: skip
        self.assertEqual((p.voci[0].descrizione, p.voci[0].capitolo), ("Installazione. Per ogni punto:\nfino a 300 m", "INDAGINI > SONDAGGI"))
        self.assertEqual(p.voci[2].descrizione, "Iniezioni eseguite così:\na) pulizia\ncompresi i materiali")
        self.assertEqual([x["tipo"] for x in p.problemi], ["senza_codice"])

    def test_tariffa_premesse_e_alberi(self):
        righe = ["PARTE E - IMPIANTI;;;;", "E01. IDRICI;;;;", ";Tubo in acciaio, in opera:;;;", "E01001;serie leggera:;;;", *(f"E01001{c};diametro {n};m;€ {n},00;" for n, c in enumerate("abcd", 1)),
                 "E01002;serie media:;;;", "E01002a;diametro 9;m;€ 9,00;", "E01003;Tubo in rame:;;;", "E01003a;diametro 5;m;€ 5,00;"]  # fmt: skip
        d = {v.codice: v for v in L.leggi("\n".join(righe * 1).encode(), "e.csv").voci}
        self.assertEqual(d["E01002a"].descrizione, "Tubo in acciaio, in opera:\nserie media:\ndiametro 9")
        self.assertEqual((d["E01003a"].descrizione, d["E01003a"].capitolo), ("Tubo in rame:\ndiametro 5", "IMPIANTI > IDRICI"))
        alberi = [*(f"C;1.0{i};Voce {i};mq;€ {i},00;;" for i in range(1, 8)), ";;Specie;Altezza mt;Fusto cm; Prezzo in zolla  €; Prezzo in vaso  €", "C;2.01.02;Acacia;3,5;18/20;;385,26", ";;;3,5;20/25;;560,37", ";;;;;;"]
        d = {v.codice: v for v in L.leggi("\n".join(alberi).encode(), "c.csv").voci}
        self.assertEqual((d["C 2.01.02 (18/20)"].prezzo, d["C 2.01.02 (20/25)"].prezzo), (D("385.26"), D("560.37")))


class PiuFile(unittest.TestCase):
    TITOLI = ("Codice", "Descrizione", "U.M.", "Prezzo")

    def parte(self, *voci) -> bytes:
        return foglio(self.TITOLI, *voci)

    def test_parti_unite_e_analisi_ignorate(self):
        analisi_ = foglio(["Codice analisi", "Codice dettaglio", "Quantità", "Prezzo unitario"], ["A.1", "R.1", 1, 99])
        c = archivio(A__xlsx=self.parte(["A.1", "Tubo", "m", 1], ["A.2", "Curva", "n", 2]), B__xlsx=self.parte(["B.1", "Muro", "m", 3], ["A.1", "Tubo", "m", 1]), AP__xlsx=analisi_)
        p = L.leggi(c, "p.zip")
        self.assertEqual([(v.codice, v.prezzo, v.capitolo) for v in p.voci], [("A.1", D(1), "A"), ("A.2", D(2), "A"), ("B.1", D(3), "B")])
        self.assertFalse(p.incerto)
        self.assertIn("Analisi dei prezzi ignorate: «AP.xlsx»", p.avvisi)

    def test_piu_formati(self):
        x = easy(articolo("Z26_1.001", prezzo("12.76"), analisi("10.00", "12.76", "40.00", "5.10")))
        uguale = foglio(["Codice", "Descrizione", "U.M.", "Prezzo"], ["Z26_1.001", "Scavo", "m³", 12.76])
        p = L.leggi_insieme([(uguale, "e.xlsx"), (x, "p.xml")])
        self.assertEqual((p.formato, len(p.voci), p.incerto), ("XML EASY", 1, False))
        self.assertIn("letto XML, non Excel", p.avvisi[0])
        altri = foglio(["Codice", "Descrizione", "U.M.", "Prezzo"], *([f"Y.{i}", "Altro", "m", i] for i in range(1, 9)))
        self.assertTrue(L.leggi_insieme([(altri, "e.xlsx"), (x, "p.xml")]).incerto)

    def test_due_versioni_o_un_file_illeggibile(self):
        a, b = (self.parte(*([f"A.{i}", "Tubo", "m", i * k] for i in range(1, 9))) for k in (1, 2))
        self.assertTrue(L.leggi_insieme([(a, "roma.xlsx"), (b, "rieti.xlsx")]).incerto)
        p = L.leggi_insieme([(a, "a.xlsx"), (b"rotto", "b.xlsx")])
        self.assertTrue(p.incerto and len(p.voci) == 8)

    def test_edizioni_diverse(self):
        a, b = (self.parte(*([f"TOS{y}_1.{i}{y}", "Tubo", "m", i] for i in range(1, 5))) for y in (26, 27))
        self.assertTrue(L.leggi_insieme([(a, "a.xlsx"), (b, "b.xlsx")]).incerto)

    def test_limiti_dell_archivio(self):
        prima = L.MASSIMO_DECOMPRESSO
        L.MASSIMO_DECOMPRESSO = 1000
        try:
            with self.assertRaisesRegex(L.PrezzarioNonValido, "troppo grande"):
                L.leggi(archivio(a__csv=b"x" * 2000), "p.zip")
        finally:
            L.MASSIMO_DECOMPRESSO = prima
        with self.assertRaises(L.PrezzarioNonValido):
            L.leggi(archivio(leggimi__rtf=b"x"), "p.zip")
        self.assertEqual(F._su("E01001a"), "E01001")


if __name__ == "__main__":
    unittest.main()
