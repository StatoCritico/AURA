"""Visura attuale sintetica per soggetto (common/patrimonio/visura_soggetto.py), su PDF sintetici con dati inventati.

I PDF si scrivono qui con pypdf (reportlab non serve): ogni cella della tabella è un oggetto di testo a sé (BT…ET),
nell'ordine e alle posizioni delle visure vere: la cella «N.», le altre celle della riga, indirizzo e «dati derivanti
da» nella stessa cella separati da una linea vuota, titoli su più blocchi, tabelle che continuano sulla pagina dopo.
L'intestazione della prima visura (numero, data) sta in un modulo XObject come nei PDF dell'Agenzia, quella della
seconda nel testo normale della pagina.
"""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject

from common.patrimonio import visura_soggetto as VS

CF_ENTE = "01234567890"
CF_PERSONA = "RSSMRA50A01Z000X"  # inventato
ENTE = "AZIENDA USL DI ESEMPIO sede in BORGO ESEMPIO (EE)"


# ------------------------------------------------------------------ PDF sintetico
def _cella(x: float, y: float, linee: list[str], dim: float = 8, passo: float | None = None) -> str:
    """Un oggetto di testo: linee una sotto l'altra («» = linea vuota)."""
    passo = passo or dim
    parti = [f"BT /F1 {dim} Tf {x} {y} Td"]
    for i, t in enumerate(linee):
        if i:
            parti.append(f"0 -{passo} Td")
        if t:
            parti.append(f"<{t.encode('cp1252').hex()}> Tj")
    parti.append("ET")
    return " ".join(parti)


def _pdf(pagine: list[dict]) -> bytes:
    w = PdfWriter()
    font = w._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"), NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
    }))  # fmt: skip
    for pg in pagine:
        p = w.add_blank_page(842, 595)
        risorse = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        contenuto = list(pg["celle"])
        if pg.get("modulo"):  # intestazione in un modulo XObject, come nei PDF dell'Agenzia
            modulo = DecodedStreamObject()
            modulo.set_data(" ".join(pg["modulo"]).encode("latin-1"))
            modulo.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"),
                           NameObject("/BBox"): ArrayObject([FloatObject(0), FloatObject(0), FloatObject(842), FloatObject(595)]),
                           NameObject("/Resources"): risorse})  # fmt: skip
            risorse[NameObject("/XObject")] = DictionaryObject({NameObject("/Fx0"): w._add_object(modulo)})
            contenuto.insert(0, "q /Fx0 Do Q")
        s = DecodedStreamObject()
        s.set_data("\n".join(contenuto).encode("latin-1"))
        p[NameObject("/Contents")] = w._add_object(s)
        p[NameObject("/Resources")] = risorse
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


def _intestazione(numero: str) -> list[str]:
    return [
        _cella(28, 529, ["Direzione Provinciale di Esempio", "Ufficio Provinciale - Territorio", "Servizi Catastali"], 10, 12),
        _cella(280, 530, ["Visura attuale sintetica per soggetto"], 20),
        _cella(267, 510, ["Situazione degli atti informatizzati al 01/12/2026"], 16),
        _cella(620, 560, ["Data: 01/12/2026 Ora: 10.00.00"], 10),
        _cella(620, 540, [f"Visura n.: {numero}"], 10),
    ]


def _richiesta(provincia: str, soggetto: str) -> list[str]:
    return [
        _cella(30, 480, ["Dati della richiesta"], 10), _cella(230, 480, [f"Terreni e Fabbricati siti in tutta la provincia di {provincia}"], 10),
        _cella(30, 460, ["Soggetto individuato"], 10), _cella(230, 460, [f"{soggetto} (CF: {CF_ENTE})"], 10),
    ]  # fmt: skip


def _titoli_fabbricati(y: float, spezzati: bool = False) -> list[str]:
    """Titoli della tabella dei fabbricati; `spezzati`: «Sez» e «Urbana» (ecc.) in blocchi separati."""
    t = [_cella(36.1, y + 5, ["N."], 9), _cella(94.5, y + 17, ["DATI IDENTIFICATIVI"], 9),
         _cella(340.2, y + 17, ["DATI DI CLASSAMENTO"], 9), _cella(631.5, y + 17, ["ALTRE INFORMAZIONI"], 9)]  # fmt: skip
    doppi = [(66.5, 59.8, "Sez", "Urbana"), (238.8, 237.9, "Zona", "Cens."), (267.0, 268.8, "Micro", "Zona"),
             (437.0, 439.0, "Superficie", "Catastale"), (616.8, 602.8, "Indirizzo", "Dati derivanti da")]  # fmt: skip
    for x1, x2, a, b in doppi:
        if spezzati:
            t += [_cella(x1, y + 4, [a], 9), _cella(x2, y - 5, [b], 9)]
        else:
            t.append(_cella(x1, y + 4, [a, b], 9))
    for x, nome in ((111.2, "Foglio"), (163.3, "Numero"), (211.0, "Sub"), (300.5, "Categoria"), (345.0, "Classe"),
                    (371.3, "Consistenza"), (509.0, "Rendita"), (738.6, "Dati Ulteriori")):  # fmt: skip
        t.append(_cella(x, y, [nome], 9))
    return t


def _riga_fabbricato(y: float, n: int, foglio, particella, sub, zona, cat, classe, consistenza, superficie, rendita,
                     altre: list[str], ulteriori: str | None) -> list[str]:  # fmt: skip
    c = [_cella(38.5, y, [str(n)])]
    for x, v in ((117, foglio), (172, particella), (216, sub), (246, zona), (312, cat), (353.5, classe), (380, consistenza),
                 (433, superficie), (502, rendita)):  # fmt: skip
        if v:
            linee = v if isinstance(v, list) else [v]
            c.append(_cella(x, y + 4 * (len(linee) - 1), linee))
    c.append(_cella(555, y + 8 * (len(altre) // 2), altre))
    if ulteriori:
        c.append(_cella(715, y, [ulteriori]))
    return c


def _titoli_terreni(y: float, sottotitoli: bool = True) -> list[str]:
    t = [_cella(35.5, y + 5, ["N."], 9), _cella(65.2, y + 13, ["DATI IDENTIFICATIVI"], 9),
         _cella(312.9, y + 13, ["DATI DI CLASSAMENTO"], 9), _cella(633.1, y + 13, ["ALTRE INFORMAZIONI"], 9)]  # fmt: skip
    for x, nome in ((59.1, "Foglio"), (101.4, "Particella"), (154.2, "Sub"), (181.5, "Porz"), (249.3, "Qualità Classe"),
                    (349.0, "Superficie(m²)"), (410.0, "Deduz."), (484.7, "Reddito"), (597.2, "Dati derivanti da"),
                    (731.5, "Dati Ulteriori")):  # fmt: skip
        t.append(_cella(x, y, [nome], 9))
    if sottotitoli:
        t += [_cella(359.3, y - 12, ["ha are ca"], 9), _cella(449.5, y - 12, ["Dominicale"], 9), _cella(513.5, y - 12, ["Agrario"], 9)]
    return t


def _riga_terreno(y: float, n: int, foglio, particella, porz, qualita, classe, ha, are, ca, deduz, dom, agr,
                  derivanti: list[str], ulteriori: str | None) -> list[str]:  # fmt: skip
    c = [_cella(37.9, y, [str(n)]), _cella(66.8, y, [foglio]), _cella(112.4, y, [particella])]
    k = len(porz)
    top = y + 4 * (k - 1)
    for x, v in ((188.4, porz), (206.0, qualita), (277.4, classe), (352.3, ha), (371.3, are), (390.3, ca), (417.3, deduz),
                 (451.9, dom), (508.9, agr)):  # fmt: skip
        if v and any(v):
            c.append(_cella(x, top if len(v) == k else y + 4 * (len(v) - 1), v))
    c.append(_cella(558.1, y + 4 * (len(derivanti) - 1), derivanti))
    if ulteriori:
        c.append(_cella(700.8, y, [ulteriori]))
    return c


def _intestazione_tabella(y: float, gruppo: int, righe: list[tuple[str, str, str]]) -> list[str]:
    c = [_cella(28, y, [f"Intestazione degli immobili indicati al n.{gruppo}"], 10),
         _cella(36.6, y - 12, ["N."]), _cella(218.4, y - 12, ["DATI ANAGRAFICI"]), _cella(485.9, y - 12, ["CODICE FISCALE"]),
         _cella(654.1, y - 12, ["DIRITTI E ONERI REALI"])]  # fmt: skip
    for i, (nome, cf, diritto) in enumerate(righe, start=1):
        yy = y - 22 - 10 * (i - 1)
        c += [_cella(38.5, yy, [str(i)]), _cella(55, yy, [nome]), _cella(494, yy, [cf + "*"]), _cella(668.8, yy, [diritto])]
    return c


def visura_sintetica() -> bytes:
    """Due visure in fila: la prima su due pagine (fabbricati che continuano sulla pagina dopo, poi terreni), la
    seconda su una pagina, con un totale dichiarato sbagliato apposta."""
    p1 = _richiesta("ESEMPIO", ENTE) + [
        _cella(30, 425, ["1. Immobili siti nel Comune di BORGO ESEMPIO (Codice Z001) Catasto dei Fabbricati"], 10),
        *_titoli_fabbricati(394.4),
        *_riga_fabbricato(352, 1, "10", "100", "1", "1", "B/2", "U", "20.474m³", "Totale: 5079 m²", "Euro 20.090,52",
                          ["VIA DELLE PROVE n. 1 Piano S1-", "T - 1-2", "", "VARIAZIONE NEL CLASSAMENTO del",
                           "01/01/2020 Pratica n. XX0000001 in atti dal", "01/01/2020 (n. 1.1/2020)"], "Annotazione"),
        *_riga_fabbricato(280, 2, "10", "100", "2", None, "A/2", "3", "12,0 vani",
                          ["Totale: 448 m²", "Totale escluse aree", "scoperte**: 427 m²"], "Euro 1.704,31",
                          ["VIA DELLE PROVE n. 1 Piano 2", "", "COSTITUZIONE del 02/02/2021 Pratica n.", "XX0000002"],
                          "Notifica Riserva"),
        _cella(755, 560, ["pag: 1 Segue"], 10),
    ]  # fmt: skip
    p2 = [
        *_titoli_fabbricati(454.4, spezzati=True),
        # unità graffata: due particelle e due subalterni nella stessa riga
        *_riga_fabbricato(412, 3, "10", ["101", "102"], ["4", "5"], None, "C/2", "1", "333m²", "Totale: 350 m²", None,
                          ["VIA DEI CAMPI Piano T", "", "COSTITUZIONE del 03/03/2022"], None),
        _cella(28, 360, ["Immobile 1:"], 10), _cella(70, 360, ["Annotazione:"], 10),
        _cella(150, 360, [" -classamento e rendita proposti (d.m. 701/94)"], 10),
        _cella(28, 344, ["Immobile 2:"], 10), _cella(70, 344, ["Notifica:"], 10), _cella(150, 344, ["Notifica n. 1/2020"], 10),
        _cella(70, 334, ["Riserva:"], 10), _cella(150, 334, ["- Inesistenza di atti legali"], 10),
        _cella(28, 318, ["Totale: vani 12,0   m² 333  m³ 20.474   Rendita: Euro 21.794,83"], 10),
        *_intestazione_tabella(298, 1, [(ENTE, CF_ENTE, "(1) Proprieta' 1/2"),
                                        ("ROSSI MARIO nato a BORGO ESEMPIO il 01/01/1950", CF_PERSONA, "(1) Proprieta' 1/2")]),
        _cella(30, 254, ["DATI DERIVANTI DA"], 8), _cella(130, 254, ["Atto del 01/01/2015 Pubblico ufficiale ESEMPIO -"], 8),
        _cella(130, 246, ["COMPRAVENDITA in atti dal 02/01/2015"], 8),
        _cella(30, 225, ["2. Immobili siti nel Comune di BORGO ESEMPIO (Codice Z001A) Sezione BORGO Catasto dei Terreni"], 10),
        *_titoli_terreni(200),
        *_riga_terreno(160, 1, "5", "50", ["-"], ["SEMINATIVO"], ["02"], [], ["75"], ["13"], ["AB"], ["Euro 74,10"],
                       ["Euro 48,50"], ["TABELLA DI VARIAZIONE del", "21/06/2021 Pratica n. XX0000003"], "Annotazione"),
        *_riga_terreno(120, 2, "5", "51", ["A", "B"], ["FRUTTETO", "SEMINATIVO"], ["01", "02"], ["1", ""], ["16", "29"],
                       ["00", "34"], ["AB", "AB"], ["Euro 52,60", "Euro 28,94"], ["Euro 19,01", "Euro 18,94"],
                       ["TABELLA DI VARIAZIONE del", "01/01/2007"], None),
        _cella(725, 560, ["pag: 2 Segue"], 10),
    ]  # fmt: skip
    p3 = [
        *_titoli_terreni(454.4, sottotitoli=False),  # continuazione: senza «ha are ca», «Dominicale», «Agrario»
        *_riga_terreno(420, 3, "5", "52", ["-"], ["BOSCO ALTO"], ["U"], [], ["70"], ["45"], ["AB"],
                       ["Euro 9,86", "Lire 19.096"], ["Euro 6,46", "Lire 12.500"], ["VARIAZIONE D'UFFICIO"], None),
        _cella(28, 380, ["Totale: Superficie 2.90.92   Redditi: Dominicale Euro 165,50   Agrario Euro 92,91"], 10),
        *_intestazione_tabella(360, 2, [(ENTE, CF_ENTE, "(1) Proprieta' 1/1")]),
        _cella(30, 320, ["DATI DERIVANTI DA"], 8), _cella(130, 320, ["Atto amministrativo DECRETO del 01/01/2014"], 8),
        _cella(28, 300, ["Totale Generale: vani 12,0   m² 333  m³ 20.474  Rendita: Euro 21.794,83"], 10),
        _cella(28, 288, ["Totale Generale: Superficie 2.90.92   Redditi: Dominicale Euro 165,50   Agrario Euro 92,91"], 10),
        _cella(28, 276, ["Unità immobiliari n. 6"], 10),
        _cella(28, 260, ["* Codice Fiscale Validato in Anagrafe Tributaria"], 8),
        _cella(725, 560, ["pag: 3 Fine"], 10),
    ]  # fmt: skip
    p4 = _intestazione("T000002/2026") + _richiesta("ESEMPIO", "AUSL DI ESEMPIO sede in BORGO ESEMPIO (EE)") + [
        _cella(30, 425, ["1. Immobili siti nel Comune di VILLA PROVA (Codice Z002) Catasto dei Fabbricati"], 10),
        *_titoli_fabbricati(394.4),
        *_riga_fabbricato(352, 1, "3", "30", None, None, "D/10", None, None, None, "Euro 784,34",
                          ["VIA RURALE n. 9 Piano T", "", "VARIAZIONE del 22/01/2014"], "Notifica Annotazione"),
        # senza indirizzo: la cella ha solo i dati derivanti
        *_riga_fabbricato(300, 2, "3", "31", "1", None, "F/6", None, None, None, None, ["COSTITUZIONE del 03/03/2026"], None),
        _cella(28, 260, ["Totale:    Rendita: Euro 784,34"], 10),
        *_intestazione_tabella(240, 1, [("AUSL DI ESEMPIO sede in BORGO ESEMPIO (EE)", CF_ENTE, "(1) Proprieta' 1/1")]),
        _cella(28, 190, ["Totale Generale:  Rendita: Euro 784,34"], 10),
        _cella(28, 178, ["Unità immobiliari n. 3"], 10),  # sbagliato apposta: le righe sono 2
        _cella(725, 560, ["pag: 1 Fine"], 10),
    ]  # fmt: skip
    modulo = _intestazione("T000001/2026")
    return _pdf([{"celle": p1, "modulo": modulo}, {"celle": p2, "modulo": modulo}, {"celle": p3, "modulo": modulo},
                 {"celle": p4}])  # fmt: skip


class VisuraSoggetto(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pdf = visura_sintetica()
        cls.visure = VS.leggi(cls.pdf)

    def test_visure_e_intestazione(self):
        self.assertEqual([v.numero for v in self.visure], ["T000001/2026", "T000002/2026"])
        v1, v2 = self.visure
        self.assertEqual((v1.data, v1.ora, v1.situazione_al, v1.provincia), ("01/12/2026", "10.00.00", "01/12/2026", "ESEMPIO"))
        self.assertEqual(v1.tipo, "Visura attuale sintetica per soggetto")
        self.assertEqual(v1.direzione, "Esempio")
        self.assertEqual((v1.soggetto, v1.codice_fiscale), (ENTE, CF_ENTE))
        self.assertEqual(v1.pagine, [1, 2, 3])
        self.assertEqual(v2.pagine, [4])
        self.assertEqual(v2.soggetto, "AUSL DI ESEMPIO sede in BORGO ESEMPIO (EE)")

    def test_conteggi_e_totali(self):
        v1, v2 = self.visure
        self.assertEqual((len(v1.unita), v1.totali["unita"], v1.fabbricati, v1.terreni), (6, 6, 3, 3))
        self.assertEqual(v1.avvisi, [])  # unità, vani, m², m³, rendite, superfici e redditi tornano
        self.assertAlmostEqual(v1.totali["rendita"], 21794.83)
        self.assertEqual(v1.totali["superficie_m2"], 29092)
        # la seconda dichiara 3 unità ma ne ha 2: avviso, non eccezione
        self.assertEqual(len(v2.unita), 2)
        self.assertIn("unità lette 2, dichiarate 3", v2.avvisi)

    def test_fabbricati(self):
        u1, u2, u3 = [u for u in self.visure[0].unita if u["catasto"] == "F"]
        self.assertEqual((u1["comune"], u1["codice_comune"], u1["foglio"], u1["particella"], u1["subalterno"]),
                         ("BORGO ESEMPIO", "Z001", "10", "100", "1"))  # fmt: skip
        self.assertEqual((u1["zona_censuaria"], u1["categoria"], u1["classe"], u1["consistenza"], u1["unita_consistenza"]),
                         ("1", "B/2", "U", 20474, "m³"))  # fmt: skip
        self.assertEqual((u1["superficie_catastale"], u1["rendita_euro"]), (5079, 20090.52))
        self.assertEqual((u1["indirizzo"], u1["piano"], u1["piani"], u1["piani_fuori_terra"]),
                         ("VIA DELLE PROVE n. 1", "S1-T-1-2", "S1;T;1;2", 3))  # fmt: skip
        self.assertTrue(u1["dati_derivanti_da"].startswith("VARIAZIONE NEL CLASSAMENTO del 01/01/2020"))
        self.assertEqual(u1["dati_ulteriori"], "Annotazione")
        self.assertEqual(u1["annotazioni"], ["Annotazione: -classamento e rendita proposti (d.m. 701/94)"])
        self.assertEqual((u2["zona_censuaria"], u2["consistenza"], u2["unita_consistenza"]), (None, 12, "vani"))
        self.assertEqual((u2["superficie_catastale"], u2["superficie_escluse_aree_scoperte"]), (448, 427))
        self.assertEqual(u2["annotazioni"], ["Notifica: Notifica n. 1/2020", "Riserva: - Inesistenza di atti legali"])
        # riga sulla pagina dopo, con i titoli spezzati in più blocchi; unità graffata
        self.assertEqual((u3["pagina"], u3["particella"], u3["subalterno"], u3["categoria"], u3["consistenza"]),
                         (2, "101", "4", "C/2", 333))  # fmt: skip
        self.assertEqual(u3["graffati"], [{"sezione": None, "foglio": "10", "particella": "102", "subalterno": "5"}])
        self.assertEqual((u3["indirizzo"], u3["piano"], u3["rendita_euro"]), ("VIA DEI CAMPI", "T", None))
        # seconda visura: gruppo D senza consistenza; unità senza indirizzo
        d, f6 = self.visure[1].unita
        self.assertEqual((d["categoria"], d["rendita_euro"], d["subalterno"], d["dati_ulteriori"]), ("D/10", 784.34, None, "Notifica Annotazione"))
        self.assertEqual((f6["indirizzo"], f6["dati_derivanti_da"]), (None, "COSTITUZIONE del 03/03/2026"))

    def test_terreni(self):
        t1, t2, t3 = [u for u in self.visure[0].unita if u["catasto"] == "T"]
        self.assertEqual((t1["codice_comune"], t1["codice_catastale"], t1["sezione"], t1["sezione_nome"]), ("Z001", "Z001A", "A", "BORGO"))
        self.assertEqual((t1["qualita"], t1["classe"], t1["superficie_m2"], t1["deduzioni"]), ("SEMINATIVO", "02", 7513, "AB"))
        self.assertEqual((t1["reddito_dominicale_euro"], t1["reddito_agrario_euro"], t1["porzione"]), (74.1, 48.5, None))
        # porzioni: superficie e redditi sommati, dettaglio per porzione
        self.assertEqual((t2["porzione"], t2["qualita"], t2["superficie_m2"]), ("A,B", "FRUTTETO / SEMINATIVO", 11600 + 2934))
        self.assertEqual((t2["reddito_dominicale_euro"], t2["reddito_agrario_euro"]), (81.54, 37.95))
        self.assertEqual([p["superficie_m2"] for p in t2["porzioni"]], [11600, 2934])
        self.assertEqual([p["classe"] for p in t2["porzioni"]], ["01", "02"])
        # pagina di continuazione senza sottotitoli; redditi in euro e in lire: si tengono gli euro
        self.assertEqual((t3["pagina"], t3["qualita"], t3["superficie_m2"]), (3, "BOSCO ALTO", 7045))
        self.assertEqual((t3["reddito_dominicale_euro"], t3["reddito_agrario_euro"]), (9.86, 6.46))

    def test_intestazione_senza_dati_personali(self):
        u = self.visure[0].unita[0]
        self.assertEqual((u["titolarita"], u["quota"], u["intestata_ente"], u["intestatari_n"]), ("Proprietà 1/2", "1/2", True, 2))
        self.assertEqual(u["intestatari"][0], {"persona_fisica": False, "diritto": "Proprietà 1/2", "quota": "1/2",
                                               "denominazione": ENTE, "codice_fiscale": CF_ENTE})  # fmt: skip
        self.assertEqual(u["intestatari"][1], {"persona_fisica": True, "diritto": "Proprietà 1/2", "quota": "1/2"})
        self.assertTrue(u["derivanti_intestazione"].startswith("Atto del 01/01/2015"))
        self.assertIn("COMPRAVENDITA", u["derivanti_intestazione"])
        testo = repr([v.vista() for v in self.visure]) + repr(VS.in_elenco(self.visure))
        self.assertNotIn(CF_PERSONA, testo)
        self.assertNotIn("ROSSI", testo)
        t = next(x for x in self.visure[0].unita if x["catasto"] == "T")
        self.assertEqual((t["titolarita"], t["intestata_ente"]), ("Proprietà 1/1", True))

    def test_in_elenco(self):
        el = VS.in_elenco(self.visure)
        self.assertEqual(len(el), 8)
        e = el[0]
        self.assertEqual({k: e[k] for k in ("catasto", "provincia", "comune", "belfiore", "sezione", "foglio", "particella", "subalterno")},
                         {"catasto": "F", "provincia": "ESEMPIO", "comune": "BORGO ESEMPIO", "belfiore": "Z001", "sezione": None,
                          "foglio": "10", "particella": "100", "subalterno": "1"})  # fmt: skip
        self.assertEqual(e["chiave"], "F-Z001--10-100-1")
        self.assertEqual(e["dati"]["indirizzo"], "VIA DELLE PROVE n. 1")
        self.assertEqual(el[2]["graffati"][0]["particella"], "102")
        terreno = el[3]
        self.assertEqual((terreno["catasto"], terreno["belfiore"], terreno["sezione"], terreno["subalterno"]), ("T", "Z001", "A", None))
        # confronto con il Catasto di AURA (elenco_ente): l'unità 10/100/1 si abbina
        from common.patrimonio import elenco_ente as EE

        c = EE.confronta(el, [EE.UnitaAura(1, 10, "Z001", None, "10", "100", "1")], [], {10: "SEDE1"})
        self.assertEqual([x["catasto_id"] for x in c.abbinati], [1])
        self.assertEqual(c.abbinati[0]["indirizzo"], "VIA DELLE PROVE n. 1")
        # stessa unità in due visure (due denominazioni): un elemento solo, con entrambe
        doppio = VS.in_elenco([self.visure[0], self.visure[0]])
        self.assertEqual(len(doppio), 6)

    def test_campi_per_allinea(self):
        from common.patrimonio.allinea import normalizza

        u = normalizza(self.visure[0].unita[0], data_visura=None, titolarita="Proprietà 1/2", intestata_ente=True)
        self.assertEqual((u["codice_comune"], u["categoria"], u["superficie_catastale"], u["rendita"], u["piano"]),
                         ("Z001", "B/2", 5079, 20090.52, "S1-T-1-2"))  # fmt: skip
        t = normalizza(next(x for x in self.visure[0].unita if x["catasto"] == "T"), data_visura=None, titolarita=None,
                       intestata_ente=None)  # fmt: skip
        self.assertEqual((t["qualita"], t["classe_terreno"], t["superficie_m2"], t["reddito_dominicale"]), ("SEMINATIVO", "02", 7513, 74.1))

    def test_pdf_strano_non_solleva(self):
        vuoto = _pdf([{"celle": [_cella(30, 500, ["Un documento qualsiasi"], 10)]}])
        v = VS.leggi(vuoto)
        self.assertEqual(len(v), 1)
        self.assertEqual(v[0].unita, [])
        self.assertTrue(any("non trovato" in a for a in v[0].avvisi))

    def test_unisci_pdf(self):
        uno = _pdf([{"celle": [_cella(30, 500, ["primo"], 10)]}, {"celle": [_cella(30, 500, ["primo bis"], 10)]}])
        with tempfile.TemporaryDirectory() as d:
            percorso = Path(d) / "secondo.pdf"
            percorso.write_bytes(self.pdf)
            dest = Path(d) / "uscita" / "unico.pdf"
            n = VS.unisci_pdf([uno, percorso], dest, ["Primo", VS.segnalibro(self.visure[0])])
            self.assertEqual(n, 2 + 4)
            r = PdfReader(dest)
            self.assertEqual(len(r.pages), 6)
            self.assertEqual([(o.title, r.get_destination_page_number(o)) for o in r.outline],
                             [("Primo", 0), ("ESEMPIO – " + ENTE + " – visura T000001/2026", 2)])  # fmt: skip
            # il PDF unito si rilegge uguale
            self.assertEqual([x.numero for x in VS.leggi(dest)], ["T000001/2026", "T000002/2026"])
            senza = Path(d) / "senza.pdf"
            VS.unisci_pdf([uno, uno], senza)
            self.assertEqual((len(PdfReader(senza).pages), PdfReader(senza).outline), (4, []))
            with self.assertRaises(ValueError):
                VS.unisci_pdf([uno], senza, ["a", "b"])


if __name__ == "__main__":
    unittest.main()
