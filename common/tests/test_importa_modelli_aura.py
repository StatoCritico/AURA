"""AURA: conversione dei modelli .docx/.odt dell'ufficio nel formato pacchetto
(deploy/manutenzione/importa_modelli_aura.py) e pacchetto AURA di partenza (pacchetto/aura).
    python -m pytest common/tests/test_importa_modelli_aura.py
"""

from __future__ import annotations

import importlib.util
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import yaml

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE))

from common.modelli import leggi_modello  # noqa: E402
from common.pacchetti import da_cartella, leggi_pacchetto  # noqa: E402

_spec = importlib.util.spec_from_file_location("importa_modelli_aura", RADICE / "deploy" / "manutenzione" / "importa_modelli_aura.py")
imp = importlib.util.module_from_spec(_spec)
sys.modules["importa_modelli_aura"] = imp
_spec.loader.exec_module(imp)

TESTO = [
    "AZIENDA USL DELLA ROMAGNA",
    "DETERMINAZIONE DEL DIRETTORE U.O. «Unità operativa»",
    "Oggetto: affidamento dei lavori di {{descrizione_lavori}} - CIG [[CIG]]",
    "IL DIRETTORE",
    "Visto il {{codice_contratti}};",
    "[se pnrr] Visto il decreto di finanziamento PNRR {{decreto_pnrr}};",
    "D E T E R M I N A",
    "di affidare i lavori all'impresa «Impresa» per euro {{importo_lavori}};",
    "[facoltativo] di trasmettere l'atto al Collegio Sindacale;",
    "Il Direttore",
    "{{firmatario}}",
]


def docx(paragrafi: list[str], spezza: bool = False) -> bytes:
    """Docx minimo; con spezza i segnaposto sono divisi su più run, come fa Word."""
    corpo = []
    for p in paragrafi:
        if spezza and len(p) > 4:
            meta = len(p) // 2
            run = f"<w:r><w:t>{escape(p[:meta])}</w:t></w:r><w:r><w:t>{escape(p[meta:])}</w:t></w:r>"
        else:
            run = f"<w:r><w:t>{escape(p)}</w:t></w:r>"
        corpo.append(f"<w:p>{run}</w:p>")
    xml = ('<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
           f'wordprocessingml/2006/main"><w:body>{"".join(corpo)}</w:body></w:document>')  # fmt: skip
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", xml)
    return b.getvalue()


def odt(paragrafi: list[str]) -> bytes:
    corpo = "".join(f"<text:p>{escape(p).replace('  ', ' <text:s/>')}</text:p>" for p in paragrafi)
    xml = ('<?xml version="1.0" encoding="UTF-8"?><office:document-content '
           'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
           'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"><office:body><office:text>'
           f"{corpo}</office:text></office:body></office:document-content>")  # fmt: skip
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("content.xml", xml)
    return b.getvalue()


class ImportaModelli(unittest.TestCase):
    def test_nome_e_tipo_campo(self):
        self.assertEqual(imp.nome_campo("Importo lavori (euro)"), "importo_lavori_euro")
        self.assertEqual(imp.nome_campo("Unità operativa"), "unita_operativa")
        self.assertEqual(imp.tipo_campo("importo_lavori_euro"), "importo")
        self.assertEqual(imp.tipo_campo("data_sal"), "data")
        self.assertEqual(imp.tipo_campo("cig"), "cig")
        self.assertEqual(imp.tipo_campo("impresa_piva"), "codice_fiscale_piva")
        self.assertEqual(imp.tipo_campo("esigenza"), "testo_lungo")

    def test_conversione_e_fasi(self):
        definizione, avvisi = imp.converti(TESTO, {"fasi": ["5"], "tipi_contratto": ["affidamenti_diretti"]}, "lavori.docx")
        m = leggi_modello(definizione).d
        self.assertEqual(m.codice, "AURA_LAVORI")
        self.assertEqual([f.numero for f in m.fasi], [1, 2, 3, 4])
        self.assertEqual(m.formula_dispositivo, "DETERMINA")
        self.assertEqual(m.classificazione.fasi, ["05"])
        self.assertEqual(m.classificazione.campo_codice, "codice_contratti")
        oggetto = next(s for s in m.fasi[0].sezioni if s.oggetto)
        self.assertEqual(oggetto.capoversi[0].testo, "affidamento dei lavori di {{descrizione_lavori}} - CIG {{cig}}")
        self.assertEqual(m.campi["importo_lavori"].tipo, "importo")
        self.assertEqual(m.campi["cig"].tipo, "cig")
        preambolo = [c for s in m.fasi[1].sezioni for c in s.capoversi]
        self.assertEqual(preambolo[1].se, "pnrr")
        self.assertEqual(m.domande[0].id, "pnrr")
        dispositivo = [c for s in m.fasi[2].sezioni for c in s.capoversi]
        self.assertTrue(dispositivo[1].facoltativo)
        self.assertFalse(dispositivo[1].testo.startswith("["))
        self.assertEqual(avvisi, [])

    def test_cartella_docx_odt_e_pacchetto(self):
        with tempfile.TemporaryDirectory() as d:
            origine, dest = Path(d) / "modelli", Path(d) / "pacchetto"
            origine.mkdir()
            (origine / "determina_lavori.docx").write_bytes(docx(TESTO, spezza=True))
            (origine / "nomina.odt").write_bytes(odt(["Oggetto: nomina del RUP {{rup}}", "IL DIRETTORE", "Visto  l'art. 15;", "DETERMINA", "di nominare {{rup}};"]))
            (origine / "rotto.docx").write_bytes(b"non zip")
            (origine / "metadati.yaml").write_text(yaml.safe_dump({"nomina.odt": {"codice": "AURA_NOMINA", "fasi": ["02"]}}))
            risultati = {r.file: r for r in imp.importa_cartella(origine, dest)}
            self.assertEqual(risultati["determina_lavori.docx"].errori, [])
            self.assertEqual(risultati["nomina.odt"].codice, "AURA_NOMINA")
            self.assertTrue(risultati["rotto.docx"].errori)
            p = leggi_pacchetto(da_cartella(dest))
            self.assertEqual(sorted(o.codice for o in p.di_tipo("modello")), ["AURA_DETERMINA_LAVORI", "AURA_NOMINA"])
            testo = (dest / "modelli" / "aura_nomina.yaml").read_text(encoding="utf-8")
            self.assertIn("Visto  l'art. 15;", testo)  # spazi di text:s conservati
            # senza --sovrascrivi non si sostituisce
            again = {r.file: r for r in imp.importa_cartella(origine, dest)}
            self.assertTrue(again["nomina.odt"].errori)


class PacchettoAura(unittest.TestCase):
    def test_pacchetto_valido_e_classificato(self):
        p = leggi_pacchetto(da_cartella(RADICE / "pacchetto" / "aura"))
        modelli = {o.codice: leggi_modello(o.sorgente).d for o in p.di_tipo("modello")}
        self.assertEqual(len(modelli), 4)
        for codice, m in modelli.items():
            self.assertTrue(codice.startswith("AURA_"))
            self.assertIsNotNone(m.classificazione, codice)
            self.assertEqual(m.classificazione.campo_codice, "codice_contratti")
            self.assertIn("D.Lgs. 36/2023", m.classificazione.codici)
            testo = (RADICE / "pacchetto" / "aura" / "modelli" / f"{codice.lower()}.yaml").read_text(encoding="utf-8")
            self.assertNotIn("267/2000", testo.split("\ncodice:")[1], f"{codice}: riferimenti al TUEL")
        self.assertEqual(modelli["AURA_LIQUIDAZIONE_SAL"].classificazione.fasi, ["45"])  # 45_Contab (v03)


if __name__ == "__main__":
    unittest.main()
