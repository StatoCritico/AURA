"""IDS: lettura difesa, specifiche in italiano, corrispondenza con gli IDS di prova del servizio (bim/tests/ids), IDS dall'ontologia.
    python -m unittest common.tests.test_bim_ids
"""

from __future__ import annotations

import json
import unittest
from datetime import date
from pathlib import Path

from common.bim import ids as I
from common.bim import ontologia as O
from common.bim import ontologia_formati as F
from common.tests.bim_finti import ONTOLOGIA

BIM = Path(__file__).resolve().parents[2] / "bim" / "tests"
TESTA = '<ids xmlns="http://standards.buildingsmart.org/IDS" xmlns:xs="http://www.w3.org/2001/XMLSchema"><info><title>T</title></info><specifications>'


def ids(specifiche: str, testa: str = TESTA) -> bytes:
    return (testa + specifiche + "</specifications></ids>").encode()


def specifica(app: str = "<entity><name><simpleValue>IFCWALL</simpleValue></name></entity>", req: str = "", attributi: str = 'name="S" ifcVersion="IFC4"',
              occorrenze: str = 'minOccurs="0" maxOccurs="unbounded"') -> str:  # fmt: skip
    return f"<specification {attributi}><applicability {occorrenze}>{app}</applicability><requirements>{req}</requirements></specification>"


class Lettura(unittest.TestCase):
    def test_gli_ids_di_prova_del_servizio_sono_quelli_letti_qui(self):
        for xml, letto in (("ids/condizioni.ids", "ids/condizioni.json"), ("web/requisiti.ids", "ids/requisiti.json")):
            self.assertEqual(I.leggi((BIM / xml).read_bytes()), json.loads((BIM / letto).read_text("utf-8")), xml)

    def test_xml_ostile(self):
        entita = b'<!DOCTYPE ids [<!ENTITY x SYSTEM "file:///etc/passwd">]>' + ids(specifica(attributi='name="&#38;x;" ifcVersion="IFC4"'))
        bomba = ('<!DOCTYPE ids [<!ENTITY a "aaaaaaaaaa">' + "".join(f'<!ENTITY {chr(98 + i)} "{f"&{chr(97 + i)};" * 10}">' for i in range(8))
                 + "]><ids><info><title>&i;</title></info></ids>").encode()  # fmt: skip
        for dati in (entita, bomba, b"<!DOCTYPE ids><ids/>"):
            with self.assertRaisesRegex(I.IdsNonValido, "DTD|XML leggibile"):
                I.leggi(dati)

    def test_file_rifiutati(self):
        for dati, parola in ((b"", "vuoto"), (b"  \n", "vuoto"), (b"ciao", "XML"), (b"<html/>", "<ids>"), (b"<ids/>", "nessuna specifica"),
                             (ids(specifica(attributi='ifcVersion="IFC4"')), "specifica 1 non ha il nome"),
                             (ids(specifica() + specifica(attributi='name="B"')), "specifica 2 non ha la versione IFC"),
                             (ids(specifica() * (I.MAX_SPECIFICHE + 1)), "al massimo"), (b"<ids>" + b" " * I.MAX_FILE, "10 MB")):  # fmt: skip
            with self.assertRaisesRegex(I.IdsNonValido, parola):
                I.leggi(dati)

    def test_codifiche(self):
        testo = '<?xml version="1.0" encoding="{}"?>' + ids(specifica(attributi='name="Così" ifcVersion="IFC4"')).decode()
        for codifica in ("UTF-8", "ISO-8859-1", "UTF-16"):
            dati = testo.format(codifica).encode(codifica)
            self.assertEqual(I.leggi(dati)["specifiche"][0]["nome"], "Così", codifica)
            self.assertIn("Così", I.in_utf8(dati).decode())
        self.assertEqual(I.leggi(b"\xef\xbb\xbf\n" + ids(specifica()))["titolo"], "T")

    def test_cio_che_non_si_capisce_resta_come_problema(self):
        casi = {
            "vincolo «totalDigits»": specifica(req='<attribute><name><simpleValue>Tag</simpleValue></name><value><xs:restriction base="xs:string">'
                                                   '<xs:totalDigits value="3"/></xs:restriction></value></attribute>'),
            "relazione «IFCRELBOH»": specifica(req='<partOf relation="IFCRELBOH"><entity><name><simpleValue>IFCSPACE</simpleValue></name></entity></partOf>'),
            "cardinalità «forse»": specifica(req='<material cardinality="forse"/>'),
            "«geometry» non è": specifica(req="<geometry/>"),
            "manca <baseName>": specifica(req="<property><propertySet><simpleValue>P</simpleValue></propertySet></property>"),
            "non è un numero": specifica(req='<property><propertySet><simpleValue>P</simpleValue></propertySet><baseName><simpleValue>B</simpleValue></baseName>'
                                             '<value><xs:restriction base="xs:double"><xs:minInclusive value="uno"/></xs:restriction></value></property>'),
            "a quali elementi": specifica(app=""), "obbligatorietà": specifica(occorrenze='minOccurs="3" maxOccurs="5"'),
        }  # fmt: skip
        for parola, s in casi.items():
            problemi = I.leggi(ids(s))["specifiche"][0]["problemi"]
            self.assertTrue(any(parola in p for p in problemi), f"{parola}: {problemi}")

    def test_obbligo(self):
        for occorrenze, obbligo in (("", "required"), ('minOccurs="1"', "required"), ('minOccurs="0"', "optional"), ('minOccurs="0" maxOccurs="0"', "prohibited")):
            s = I.leggi(ids(specifica(occorrenze=occorrenze)))["specifiche"][0]
            self.assertEqual((s["obbligo"], s["problemi"]), (obbligo, []), occorrenze)

    def test_in_italiano(self):
        s = {x["nome"]: x for x in I.in_italiano(I.leggi((BIM / "ids/condizioni.ids").read_bytes()))}
        self.assertEqual(s["Resistenza al fuoco"]["richiede"], ["Proprietà «FireRating» del gruppo «Pset_WallCommon» = uno fra «REI 60» e «REI 120» (tipo IFCLABEL)"])
        self.assertEqual(s["Resistenza al fuoco"]["si_applica_a"], [f"Classe {I._classe('IFCWALL')}"])
        self.assertIn("(IfcWall)", s["Resistenza al fuoco"]["si_applica_a"][0])
        self.assertEqual(s["Limiti"]["richiede"][0].split(" = ")[1], "almeno 0,1 e minore di 0,28 (tipo IFCTHERMALTRANSMITTANCEMEASURE)")
        self.assertTrue(s["Proprietà vietata"]["richiede"][0].startswith("Vietato: proprietà"))
        self.assertTrue(s["Facoltativa ma sbagliata"]["richiede"][0].startswith("Se c'è: proprietà"))
        self.assertIn("almeno 3 e al massimo 6 caratteri", s["Lunghezza del nome"]["richiede"][0])
        self.assertTrue(s["Al piano"]["richiede"][0].startswith("Si trova in"))
        self.assertEqual(s["Niente arredi"]["obbligo_testo"], "Nel modello non deve esserci nessun elemento così")
        self.assertTrue(all(x["si_applica_a"] for x in s.values()))

    def test_impronta(self):
        a = I.leggi(ids(specifica()))
        self.assertEqual(I.impronta(a), I.impronta(I.leggi(ids(specifica(), TESTA.replace(">T<", ">Altro titolo<")))))
        self.assertNotEqual(I.impronta(a), I.impronta(I.leggi(ids(specifica() * 2))))

    def test_dall_ontologia_senza_problemi(self):
        xml, _ = F.a_ids(O.da_json(ONTOLOGIA), data=date(2026, 12, 25))
        letto = I.leggi(xml)
        self.assertTrue(letto["specifiche"])
        self.assertEqual([p for s in letto["specifiche"] for p in s["problemi"]], [])
        facoltative = [f for s in letto["specifiche"] for f in s["condizioni"] if f["cardinalita"] == "optional"]
        self.assertTrue(facoltative and all(f.get("value") for f in facoltative))


if __name__ == "__main__":
    unittest.main()
