"""Carta intestata con i dati dell'unità operativa, impaginazione del testo e RUP con incarichi ad interim (nomi inventati)."""

from __future__ import annotations

import io
import unittest
import zipfile
from types import SimpleNamespace as N

from lxml import etree

from common import odt
from common.contratti import dichiarazioni as D
from common.contratti import unita as U

A = N(id="a", codice="GEN", descrizione="U.O. Impianti Esempio", responsabile="Ing. Mario Rossi", qualifica="Direttore",
      telefono="000 1", fax=None, peo="a@esempio.it", pec=None, sede=None)  # fmt: skip
B = N(id="b", codice="NORD", descrizione="U.O. Attività Tecniche Nord", responsabile=None, qualifica=None, telefono=None,
      fax=None, peo=None, pec=None, sede=None)  # fmt: skip


def _carta() -> bytes:
    """Carta con un segnaposto spezzato in due pezzi e uno a piè di pagina."""
    corpo = ('<text:span text:style-name="G">{{uo_</text:span><text:span>nome}} – sede</text:span>', "{{uo_pec}}", "{{intestazione}}",
             "{{preambolo}}", "{{dispositivo}}", "{{chiusura}}")  # fmt: skip
    base = odt.nuovo_odt(list(corpo), xml_grezzo=True)
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(base)) as z, zipfile.ZipFile(out, "w") as w:
        for i in z.infolist():
            dati = z.read(i.filename)
            if i.filename == "styles.xml":
                dati = dati.replace(b'style:page-layout-name="A4"/>', b'style:page-layout-name="A4"><style:footer xmlns:text="' + odt.NS["text"].encode()
                                    + b'"><text:p>Tel. {{uo_telefono}} - Fax {{uo_fax}}</text:p></style:footer></style:master-page>')  # fmt: skip
            w.writestr(i, dati)
    return out.getvalue()


def _piede(doc: bytes) -> str:
    r = etree.fromstring(zipfile.ZipFile(io.BytesIO(doc)).read("styles.xml"))
    return "".join(r.find(".//style:footer", odt.NS).itertext())


class Carta(unittest.TestCase):
    def test_dati_dell_unita_e_aspetto(self):
        parti = {"intestazione": "DICHIARAZIONE DEL RUP", "preambolo": "Premesso che\nDICHIARA:\n- primo;\n(Sottoscritto digitalmente)\n* * * * *\n* Nota\ntesto",
                 "dispositivo": "", "chiusura": "fine"}  # fmt: skip
        doc = odt.compila(_carta(), parti, impagina=True, fissi=U.valori_carta(A))
        testo = odt.estrai_testo(doc)
        self.assertTrue(testo.startswith("U.O. Impianti Esempio – sede\n\nDICHIARAZIONE DEL RUP\nPremesso che\nDICHIARA:\n- primo;"))
        self.assertNotIn("{{", testo)
        self.assertNotIn("[[", testo)  # la parte vuota sparisce
        self.assertEqual(_piede(doc), "Tel. 000 1")  # senza fax sparisce anche l'etichetta
        _, r = odt._leggi_content(doc)
        stili = {odt._testo_paragrafo(p): p.get(odt._TEXT + "style-name") for p in odt._paragrafi(r)}
        attesi = {"DICHIARAZIONE DEL RUP": "Titolo", "Premesso che": "Corpo", "DICHIARA:": "Formula", "- primo;": "Elenco",
                  "(Sottoscritto digitalmente)": "Firma", "* * * * *": "Formula", "* Nota": "NotaTitolo", "testo": "NotaCorpo"}  # fmt: skip
        self.assertEqual({k: stili[k] for k in attesi}, {k: f"Aura{v}_Standard" for k, v in attesi.items()})
        definiti = {s.get(odt._con_prefisso("style:name")) for s in r.iter(odt._con_prefisso("style:style"))}
        self.assertLessEqual({s for s in stili.values() if s.startswith("Aura")}, definiti)

    def test_senza_unita_le_righe_restano_vuote(self):
        doc = odt.compila(_carta(), dict.fromkeys(odt.PARTI, "x"), impagina=True, fissi=U.valori_carta(None))
        self.assertTrue(odt.estrai_testo(doc).startswith("\n\nx"))
        self.assertEqual(_piede(doc), "")

    def test_carta_senza_segnaposto(self):
        carta = odt.con_parti(odt.nuovo_odt(["Ufficio", "", ""]))
        self.assertEqual(odt.estrai_testo(carta), "Ufficio\n{{intestazione}}\n{{preambolo}}\n{{dispositivo}}\n{{chiusura}}")
        self.assertEqual(odt.con_parti(carta), carta)


class Interim(unittest.TestCase):
    def test_unita_del_rup(self):
        scelte = {"unita": [{"struttura_id": "b", "interim": True}, {"struttura_id": "a", "interim": False}, {"struttura_id": "tolta"}]}
        elenco = U.unita(scelte, [A, B])
        self.assertEqual([(u["id"], u["interim"]) for u in elenco], [("a", False), ("b", True)])
        self.assertEqual(U.testo_servizio(None, elenco, "a"), "l’U.O. Impianti Esempio")
        self.assertEqual(U.testo_servizio(None, elenco, "b"), "l’U.O. Impianti Esempio e, con incarico ad interim, presso l’U.O. Attività Tecniche Nord")
        # senza scelte: la struttura con il nome scritto nell'anagrafica
        for testo in ("Attività tecniche NORD", "Unità Operativa Attivita Tecniche Nord", "U.O. Attività Tecniche Nord", "nord"):
            self.assertEqual([u["id"] for u in U.unita({"unita_operativa": testo}, [A, B])], ["b"], testo)
        self.assertEqual(U.unita({"unita_operativa": "Altro"}, [A, B]), [])
        self.assertEqual([U.con_articolo(x) for x in ("Servizio X", "Direzione Y", "Staff Z")], ["il Servizio X", "la Direzione Y", "lo Staff Z"])

    def test_dichiarazione(self):
        d = D.dati_da_anagrafica({"nome": "Mario", "cognome": "Rossi", "qualifica": "Dirigente", "unita_operativa": None},
                                 U.unita({"unita": [{"struttura_id": "a"}]}, [A]), "a")  # fmt: skip
        self.assertEqual((d["dichiarante_qualifica"], d["dichiarante_servizio"]), ("Dirigente", "l’U.O. Impianti Esempio"))


if __name__ == "__main__":
    unittest.main()
