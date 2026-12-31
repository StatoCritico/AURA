"""Accesso agli atti: termini, bozze, copia oscurata senza testo (dati inventati)."""

from __future__ import annotations

import io
import re
import unittest
from datetime import date
from pathlib import Path

from common.accesso_atti import bozze as B
from common.accesso_atti import norme as N
from common.accesso_atti import oscuramento as O
from common.accesso_atti import termini as T
from common.accesso_atti.modelli import Controinteressato, DocumentoAccesso, Lettera, Richiesta

RADICE = Path(__file__).resolve().parents[2]
OGGI = date(2026, 5, 20)


def ric(tipo=N.DOCUMENTALE, **k) -> Richiesta:
    return Richiesta(**{"id": 1, "numero": 3, "anno": 2026, "tipo": tipo, "richiedente": "Mario Prova", "data": date(2026, 5, 4), "oggetto": "Offerta tecnica",
                        "stato": N.RICEVUTA, "oscuramento_negato": False, **k})  # fmt: skip


def contro(**k) -> Controinteressato:
    return Controinteressato(nome="Alfa srl", **k)


class Termini(unittest.TestCase):
    def test_trenta_giorni(self):
        for tipo in N.TIPI:
            self.assertEqual(T.calcola(ric(tipo), [], OGGI, vecchio=False).scadenza, date(2026, 6, 3), tipo)

    def test_correzione_ricomincia(self):
        t = T.calcola(ric(correzione_chiesta=date(2026, 5, 8)), [], OGGI)
        self.assertTrue(t.sospeso and t.scadenza is None)
        t = T.calcola(ric(correzione_chiesta=date(2026, 5, 8), correzione_ricevuta=date(2026, 5, 18)), [], OGGI)
        self.assertEqual(t.scadenza, date(2026, 6, 17))

    def test_controinteressati(self):
        c = contro(comunicazione=date(2026, 5, 6), ricevuta=date(2026, 5, 7))
        t = T.calcola(ric(), [c], OGGI)  # documentale: 10 giorni per opporsi, il termine non si sospende
        self.assertEqual((t.scadenza, t.decidere_dal), (date(2026, 6, 3), date(2026, 5, 18)))
        t = T.calcola(ric(N.GENERALIZZATO), [c], OGGI)  # sospeso dal 6 al 17 maggio: 11 giorni
        self.assertEqual((t.scadenza, t.sospeso, t.provvisorio), (date(2026, 6, 14), False, False))
        c.opposizione = date(2026, 5, 10)
        self.assertEqual(T.calcola(ric(N.GENERALIZZATO), [c], OGGI).scadenza, date(2026, 6, 7))
        t = T.calcola(ric(N.GENERALIZZATO), [contro(comunicazione=date(2026, 5, 15))], OGGI)
        self.assertTrue(t.sospeso and t.provvisorio and t.decidere_dal is None)

    def test_consegna_dopo_l_opposizione(self):
        c = contro(comunicazione=date(2026, 5, 6), ricevuta=date(2026, 5, 7), opposizione=date(2026, 5, 10))
        self.assertIsNone(T.calcola(ric(N.GENERALIZZATO, esito=N.ACCOLTA), [c], OGGI).consegnare_dal)
        c.avviso_ricevuto = date(2026, 5, 20)
        self.assertEqual(T.calcola(ric(N.GENERALIZZATO, esito=N.ACCOLTA), [c], OGGI).consegnare_dal, date(2026, 6, 4))

    def test_gara(self):
        self.assertEqual(T.calcola(ric(N.GARA), [], OGGI, vecchio=True).note, [T.NON_CALCOLATE])
        self.assertIn("prima dell'aggiudicazione", " ".join(T.calcola(ric(N.GARA), [], OGGI, vecchio=False).note))
        t = T.calcola(ric(N.GARA, aggiudicazione=date(2026, 5, 12), oscuramento_negato=True), [], OGGI, vecchio=False)
        self.assertEqual(t.consegnare_dal, date(2026, 5, 23))


class Bozze(unittest.TestCase):
    def test_testi(self):
        doc = [DocumentoAccesso(nome="Offerta.pdf", decisione="oscurato"), DocumentoAccesso(nome="Relazione.pdf", decisione="escluso", motivo="relazione riservata")]
        r = ric(motivazione="Seconda classificata", contatti="mario@prova.example")
        _, t = B.componi(B.CONTROINTERESSATI, r, doc, [], scritto_a=contro())
        self.assertIn("Entro 10 giorni", t)
        self.assertNotIn("Mario Prova", t)  # il nome di chi chiede lo aggiunge l'ufficio, se deve
        r.esito, r.esito_motivo = N.PARZIALE, "Segreti tecnici"
        _, t = B.componi(B.PARZIALE, r, doc, [], contratto="26L99")
        for atteso in ("A Mario Prova\nmario@prova.example\nOggetto:", "accolta in parte", "- Offerta.pdf, con parti oscurate;", "- Relazione.pdf: relazione riservata;", "Motivi: Segreti tecnici", "TAR"):
            self.assertIn(atteso, t)
        r.esito, r.differita_al = N.DIFFERITA, date(2026, 9, 1)
        self.assertIn("differito fino al 01/09/2026", B.componi(B.PARZIALE, r, doc, [])[1])
        r.esito_motivo = None
        self.assertIn("Motivi: Da verificare", B.componi(B.DINIEGO, r, [], [])[1])


def pdf(pagine: list[tuple[int, list[str]]], titolo: str = "Atto di Mario Rossi") -> bytes:
    """PDF di prova scritto a mano (nessuna libreria in più): righe di testo, con la rotazione della pagina."""
    oggetti = ["<</Type/Catalog/Pages 2 0 R>>", "", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>", f"<</Title({titolo})/Author(Mario Rossi)>>"]
    figli = []
    for rotazione, righe in pagine:
        n = len(oggetti) + 1
        figli.append(f"{n} 0 R")
        flusso = "BT /F1 12 Tf 60 500 Td 20 TL " + " ".join(f"({x}) Tj T*" for x in righe) + " ET"
        oggetti += [f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 595]/Rotate {rotazione}/Resources<</Font<</F1 3 0 R>>>>/Contents {n + 1} 0 R>>",
                    f"<</Length {len(flusso)}>>\nstream\n{flusso}\nendstream"]  # fmt: skip
    oggetti[1] = f"<</Type/Pages/Kids[{' '.join(figli)}]/Count {len(figli)}>>"
    uscita, posizioni = "%PDF-1.4\n", []
    for i, o in enumerate(oggetti, 1):
        posizioni.append(len(uscita))
        uscita += f"{i} 0 obj\n{o}\nendobj\n"
    x = len(uscita)
    uscita += f"xref\n0 {len(oggetti) + 1}\n0000000000 65535 f \n" + "".join(f"{p:010d} 00000 n \n" for p in posizioni)
    return (uscita + f"trailer\n<</Size {len(oggetti) + 1}/Root 1 0 R/Info 4 0 R>>\nstartxref\n{x}\n%%EOF\n").encode("latin-1")


RIGHE = ["Il signor Mario Rossi abita in via Prova", "Il contratto vale mille euro"]


class Oscuramento(unittest.TestCase):
    def setUp(self):
        try:
            import pypdfium2  # noqa: F401
        except ImportError:
            self.skipTest("pypdfium2 non installato")

    def _copri(self, contenuto, testo="Mario Rossi", **k):
        return O.oscura(contenuto, [O.Copertura(p.numero, i, i + len(testo)) for p in O.pagine(contenuto) if (i := p.testo.find(testo)) >= 0], **k)

    def test_il_testo_coperto_non_c_e_piu(self):
        from pypdf import PdfReader

        originale = pdf([(0, RIGHE), (90, RIGHE)])
        self.assertIn("Mario Rossi", PdfReader(io.BytesIO(originale)).pages[0].extract_text())
        c = self._copri(originale)
        self.assertEqual((c.pagine, c.coperte), (2, 2))
        letto = PdfReader(io.BytesIO(c.contenuto))
        self.assertEqual([p.extract_text().strip() for p in letto.pages], ["", ""])
        self.assertFalse(letto.metadata)
        self.assertNotIn("/Font", str(letto.pages[0]))
        for oggetto in range(1, len(letto.xref[0]) + 1):  # nemmeno nei flussi, decompressi
            o = letto.get_object(oggetto)
            grezzo = o.get_data() if hasattr(o, "get_data") else str(o).encode()
            for parola in (b"Mario", b"Rossi", b"contratto"):
                self.assertNotIn(parola, grezzo)

    def test_copre_i_punti_giusti(self):
        """Sull'immagine: dov'era il nome è tutto nero, il resto della riga è rimasto. Anche nella pagina ruotata."""
        import pypdfium2 as P

        for rotazione in (0, 90):
            originale = pdf([(rotazione, RIGHE)])
            bianca, coperta = (P.PdfDocument(x)[0].render(scale=1, grayscale=True) for x in (O.oscura(originale, []).contenuto, self._copri(originale).contenuto))
            neri = lambda b: sum(1 for x in bytes(b.buffer) if x < 40)  # noqa: E731
            diversi = [i for i, (a, b) in enumerate(zip(bytes(bianca.buffer), bytes(coperta.buffer), strict=True)) if a != b]
            xs, ys = {i % bianca.stride for i in diversi}, {i // bianca.stride for i in diversi}
            lungo, corto = (xs, ys) if rotazione == 0 else (ys, xs)
            self.assertTrue(50 < max(lungo) - min(lungo) < 80 and max(corto) - min(corto) < 22, (rotazione, min(xs), max(xs), min(ys), max(ys)))
            self.assertGreater(neri(coperta), neri(bianca) + 500)

    def test_pagine_intere_ed_escluse(self):
        c = self._copri(pdf([(0, RIGHE), (0, RIGHE), (0, RIGHE)]), testo="non c'è", pagine_intere=[1], escluse=[2])
        self.assertEqual((c.pagine, c.pagine_coperte), (2, [1]))
        with self.assertRaises(O.NonOscurabile):
            O.oscura(pdf([(0, RIGHE)]), [], escluse=[1])

    def test_rifiuti(self):
        self.assertIsNone(O.ammesso("docx"))
        for f in ("xlsx", "p7m", "jpg", "zip", None):
            self.assertTrue(O.ammesso(f), f)
        with self.assertRaises(O.NonOscurabile):
            O.pagine(b"non un pdf")
        with self.assertRaises(O.NonOscurabile):
            O.oscura(pdf([(0, RIGHE)]), [O.Copertura(1, 0, 9999)])
        self.assertTrue(O.pagine(pdf([(0, [])]))[0].senza_testo)


class Schema(unittest.TestCase):
    def test_migrazione(self):
        sql = (RADICE / "deploy/k8s/sql/0247_accesso_atti.sql").read_text(encoding="utf-8")
        for m in (Richiesta, Controinteressato, DocumentoAccesso, Lettera):
            corpo = re.search(rf"CREATE TABLE IF NOT EXISTS {m.__tablename__} \((.*?)\n\) ENGINE", sql, re.S)[1]
            self.assertEqual(set(re.findall(r"^  ([a-z_0-9]+) [A-Z]", corpo, re.M)), {c.name for c in m.__table__.columns}, m.__tablename__)

    def test_fuori_dalla_chat(self):
        from common.chat_dati import CATALOGO

        self.assertFalse([k for k, v in CATALOGO.items() if k.startswith("accesso_") or v.modello.__tablename__.startswith("accesso_")])


if __name__ == "__main__":
    unittest.main()
