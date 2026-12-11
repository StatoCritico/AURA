"""R2 (MikeOSS) - Cronologia delle versioni (common/versioni.py): impronta SHA-256 dei byte
scritti, copia indirizzata dal contenuto nella cartella delle versioni, numeri progressivi per
oggetto, versione nuova solo se il contenuto (testo normalizzato) cambia, conservazione delle
copie per 10 anni (pulizia, anche con la copia condivisa), verifica nei quattro casi (identico, modificato fuori da AURA, file mancante, non
verificabile), ripristino (nuova versione «sistema» e conservazione del contenuto cambiato fuori
da AURA), confronto testuale, versioni segnate «cancellate». SQLite in memoria.
    python -m unittest common.tests.test_versioni
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from common import versioni as V
from common.models import Base, Ente, VersioneDocumento
from common.testing import crea_odt


def docx(paragrafi: list[str]) -> bytes:
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    corpo = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragrafi)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        zf.writestr("word/document.xml", f'<w:document xmlns:w="{w}"><w:body>{corpo}</w:body></w:document>')
    return out.getvalue()


def pdf(righe: list[str], data: str = "20261211000000") -> bytes:
    """PDF minimale con il testo [righe] e la data di creazione [data] nei metadati (come il
    converter: stesso testo, byte diversi)."""
    flusso = "BT /F1 12 Tf 72 720 Td 14 TL " + " ".join(f"({r}) '" for r in righe) + " ET"
    oggetti = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        " /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(flusso)} >>\nstream\n{flusso}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Producer (LibreOffice) /CreationDate (D:{data}) >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    posizioni = []
    for i, o in enumerate(oggetti, 1):
        posizioni.append(out.tell())
        out.write(f"{i} 0 obj\n{o}\nendobj\n".encode())
    xref = out.tell()
    out.write(f"xref\n0 {len(oggetti) + 1}\n0000000000 65535 f \n".encode())
    for p in posizioni:
        out.write(f"{p:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(oggetti) + 1} /Root 1 0 R /Info 6 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


class Versioni(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.copie = Path(self.tmp.name) / "versioni"
        self.contratti = Path(self.tmp.name) / "CONTRATTI" / "25" / "L" / "25L07_DV" / "09_Atto"
        self.contratti.mkdir(parents=True)
        self.motore = create_async_engine("sqlite+aiosqlite://")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        self.s = AsyncSession(self.motore, expire_on_commit=False)
        ente = Ente(codice="ausl", nome="AUSL", moduli_json=[], dati_json={})
        self.s.add(ente)
        await self.s.flush()
        self.ente = ente.id

    async def asyncTearDown(self):
        await self.s.close()
        await self.motore.dispose()
        self.tmp.cleanup()

    async def _scrivi(self, nome: str, contenuto: bytes, **kw) -> VersioneDocumento:
        file = self.contratti / nome
        file.write_bytes(contenuto)
        return await V.registra_versione(
            self.s, ente_id=self.ente, oggetto="bozza", oggetto_id="b1", contenuto=contenuto,
            nome_file=nome, percorso=str(file), cartella=self.copie, **kw,
        )  # fmt: skip

    # --- impronta e copia ---

    async def test_impronta_copia_e_numeri(self):
        odt = crea_odt(["Determina", "Primo capoverso"])
        v1 = await self._scrivi("atto.odt", odt)
        self.assertEqual(v1.numero, 1)
        self.assertEqual(v1.sha256, hashlib.sha256(odt).hexdigest())
        self.assertEqual((v1.dimensione, v1.formato, v1.origine), (len(odt), "odt", "utente"))
        copia = self.copie / v1.percorso_copia
        self.assertEqual(copia.read_bytes(), odt)
        self.assertEqual(copia.name, v1.sha256)  # indirizzata dal contenuto
        self.assertTrue(v1.percorso_copia.startswith(f"{self.ente}/{v1.sha256[:2]}/"))
        # stessi byte nello stesso file: nessuna versione nuova
        stessa = await V.registra_versione(self.s, ente_id=self.ente, oggetto="bozza", oggetto_id="b1",
                                           contenuto=odt, nome_file="atto.odt", percorso=v1.percorso,
                                           cartella=self.copie)  # fmt: skip
        self.assertEqual(stessa.id, v1.id)
        # stessi byte in un file nuovo: stesso contenuto, nessuna versione nuova
        self.assertEqual((await self._scrivi("atto (2).odt", odt)).id, v1.id)
        # contenuto cambiato: versione 2
        v2 = await self._scrivi("atto (3).odt", crea_odt(["Determina", "Capoverso riscritto"]), origine="ia")
        self.assertEqual((v2.numero, v2.origine), (2, "ia"))
        # numerazione per oggetto
        altro = await V.registra_versione(self.s, ente_id=self.ente, oggetto="verbale", oggetto_id="b1",
                                          contenuto=b"x", nome_file="verbale.pdf", cartella=self.copie)  # fmt: skip
        self.assertEqual(altro.numero, 1)
        with self.assertRaises(ValueError):
            await V.registra_versione(self.s, ente_id=self.ente, oggetto="bozza", oggetto_id="b1", contenuto=b"x",
                                      nome_file="x", origine="chissà", cartella=self.copie)  # fmt: skip

    async def test_copia_non_riuscita_non_ferma(self):
        bloccata = Path(self.tmp.name) / "file-al-posto-della-cartella"
        bloccata.write_text("x")
        v = await V.registra_versione(self.s, ente_id=self.ente, oggetto="bozza", oggetto_id="b1",
                                      contenuto=b"abc", nome_file="a.pdf", cartella=bloccata)  # fmt: skip
        self.assertIsNone(v.percorso_copia)
        self.assertEqual(v.sha256, V.impronta(b"abc"))
        self.assertFalse(V.versione_out(v)["ripristinabile"])

    async def test_cartella_predefinita(self):
        vecchie = {k: os.environ.pop(k, None) for k in (V.AMBIENTE_CARTELLA, "ARCHIVIO_DIR")}
        try:
            self.assertEqual(V.cartella_versioni("/dati"), Path("/dati/versioni"))
            self.assertEqual(V.cartella_versioni(), Path(V.ARCHIVIO_PREDEFINITO) / "versioni")
            os.environ[V.AMBIENTE_CARTELLA] = "/altrove"
            self.assertEqual(V.cartella_versioni("/dati"), Path("/altrove"))
        finally:
            os.environ.pop(V.AMBIENTE_CARTELLA, None)
            for k, val in vecchie.items():
                if val is not None:
                    os.environ[k] = val

    # --- verifica ---

    async def test_verifica_quattro_casi(self):
        v = await self._scrivi("atto.odt", crea_odt(["A"]))
        self.assertEqual((await V.verifica(v, self.copie)).esito, V.IDENTICO)
        # modificato fuori da AURA
        Path(v.percorso).write_bytes(crea_odt(["A cambiato"]))
        esito = await V.verifica(v, self.copie)
        self.assertEqual((esito.esito, esito.file, esito.copia), (V.MODIFICATO, V.MODIFICATO, V.IDENTICO))
        self.assertNotEqual(esito.sha256_file, v.sha256)
        # mancante
        Path(v.percorso).unlink()
        self.assertEqual((await V.verifica(v, self.copie)).esito, V.MANCANTE)
        # fuori dall'archivio ammesso: come mancante
        Path(v.percorso).write_bytes(crea_odt(["A"]))
        self.assertEqual((await V.verifica(v, self.copie, lambda p: False)).esito, V.MANCANTE)
        # senza impronta: non verificabile
        vecchia = VersioneDocumento(ente_id=self.ente, oggetto="bozza", oggetto_id="b1", numero=9,
                                    nome_file="vecchio.odt", percorso=v.percorso, sha256=None)  # fmt: skip
        self.assertEqual((await V.verifica(vecchia, self.copie)).esito, V.NON_VERIFICABILE)
        # scaricamento (nessun file nella cartella): conta la copia
        scaricata = await V.registra_versione(self.s, ente_id=self.ente, oggetto="bozza", oggetto_id="b1",
                                              contenuto=b"%PDF-1.4 prova", nome_file="atto.pdf", cartella=self.copie)  # fmt: skip
        self.assertEqual((await V.verifica(scaricata, self.copie)).esito, V.IDENTICO)
        (self.copie / scaricata.percorso_copia).write_bytes(b"alterata")
        e = await V.verifica(scaricata, self.copie)
        self.assertEqual((e.esito, e.file), (V.MODIFICATO, None))
        self.assertIn("alterata", e.messaggio)

    # --- ripristino ---

    async def test_ripristino(self):
        v1 = await self._scrivi("atto.odt", crea_odt(["Versione uno"]))
        Path(v1.percorso).write_bytes(crea_odt(["Cambiato a mano"]))  # fuori da AURA
        nuova, creata, scritto = await V.ripristina(self.s, v1, autore_id=None, cartella=self.copie)
        self.assertTrue(creata)
        self.assertEqual(str(scritto), v1.percorso)
        self.assertEqual((nuova.numero, nuova.origine), (3, "sistema"))
        self.assertEqual(nuova.nota, "ripristino della versione 1")
        self.assertEqual(Path(v1.percorso).read_bytes(), crea_odt(["Versione uno"]))
        self.assertEqual((await V.verifica(v1, self.copie)).esito, V.IDENTICO)
        # il contenuto cambiato fuori da AURA è conservato come versione 2 («importazione»)
        v2 = await V.versione(self.s, self.ente, "bozza", "b1", 2)
        self.assertEqual(v2.origine, "importazione")
        self.assertIn("prima del ripristino della versione 1", v2.nota)
        self.assertEqual(V.leggi_copia(self.copie, v2), crea_odt(["Cambiato a mano"]))
        # file mancante: si riscrive al suo posto; contenuto uguale all'ultima: nessuna versione nuova
        Path(v1.percorso).unlink()
        ultima, creata, _ = await V.ripristina(self.s, v1, autore_id=None, cartella=self.copie)
        self.assertTrue(Path(v1.percorso).is_file())
        self.assertFalse(creata)
        self.assertEqual(ultima.numero, 3)

    async def test_ripristino_di_uno_scaricamento_e_rifiuti(self):
        s = await V.registra_versione(self.s, ente_id=self.ente, oggetto="bozza", oggetto_id="b1",
                                      contenuto=b"%PDF-1.4 x", nome_file="atto.pdf", cartella=self.copie)  # fmt: skip
        with self.assertRaises(V.VersioneNonRipristinabile):  # nessuna cartella
            await V.ripristina(self.s, s, autore_id=None, cartella=self.copie)
        _, _, scritto = await V.ripristina(self.s, s, autore_id=None, cartella=self.copie, destinazione=self.contratti)
        self.assertEqual(scritto.parent, self.contratti)
        self.assertEqual(scritto.read_bytes(), b"%PDF-1.4 x")
        # copia alterata: non si ripristina
        (self.copie / s.percorso_copia).write_bytes(b"alterata")
        with self.assertRaises(V.VersioneNonRipristinabile):
            await V.ripristina(self.s, s, autore_id=None, cartella=self.copie, destinazione=self.contratti)
        # senza impronta
        vecchia = VersioneDocumento(ente_id=self.ente, oggetto="bozza", oggetto_id="b1", numero=99, nome_file="x.odt")
        with self.assertRaises(V.VersioneNonRipristinabile):
            await V.ripristina(self.s, vecchia, autore_id=None, cartella=self.copie, destinazione=self.contratti)

    # --- confronto ---

    async def test_confronto(self):
        righe = ["Uno", "Due", "Tre", "Quattro", "Cinque", "Sei", "Sette", "Otto", "Nove", "Dieci"]
        a = await self._scrivi("a.odt", crea_odt(righe))
        b = await self._scrivi("b.odt", crea_odt(["Uno", "Due", "Tre bis", *righe[3:], "Undici"]))
        d = await V.confronta(a, b, cartella=self.copie)
        self.assertEqual((d["da"], d["a"], d["aggiunte"], d["tolte"], d["identici"]), (1, 2, 2, 1, False))
        tipi = [(r["tipo"], r.get("testo")) for r in d["righe"]]
        self.assertIn(("tolta", "Tre"), tipi)
        self.assertIn(("aggiunta", "Tre bis"), tipi)
        self.assertIn(("aggiunta", "Undici"), tipi)
        self.assertIn(("salto", None), tipi)  # le righe uguali lontane dalle modifiche sono riassunte
        # DOCX e testi uguali
        c = await self._scrivi("c.docx", docx(["Uno", "Due"]))
        e = await self._scrivi("e.docx", docx(["Uno", "Due", "Tre"]))
        self.assertEqual((await V.confronta(c, e, cartella=self.copie))["aggiunte"], 1)
        self.assertEqual(await V.testo_documento(docx(["Uno", "Due"]), "docx"), "Uno\nDue")
        with self.assertRaises(V.ConfrontoNonDisponibile):
            await V.testo_documento(b"xx", "xlsx")
        self.assertFalse(V.confronta_testi("a\nb", "a\nc")["identici"])
        self.assertTrue(V.confronta_testi("a\nb", "a\nb")["identici"])

    # --- versioni solo se il contenuto cambia (decisione dell'11/12/2026) ---

    async def _scaricamento(self, contenuto: bytes, formato: str, sorgente: bytes | None = None, oggetto="bozza"):
        return await V.registra_versione(self.s, ente_id=self.ente, oggetto=oggetto, oggetto_id="b1",
                                         contenuto=contenuto, nome_file=f"atto.{formato}", formato=formato,
                                         cartella=self.copie, sorgente=sorgente)  # fmt: skip

    async def test_due_pdf_identici_una_versione(self):
        a = await self._scaricamento(pdf(["Determina n. 1", "Oggetto: lavori"], "20261211090000"), "pdf")
        b = await self._scaricamento(pdf(["Determina n. 1", "Oggetto:   lavori"], "20261211100000"), "pdf")
        self.assertNotEqual(V.impronta(pdf(["x"], "1")), V.impronta(pdf(["x"], "2")))  # byte diversi
        self.assertEqual(b.id, a.id)
        self.assertEqual(len(await V.elenco(self.s, self.ente, "bozza", "b1")), 1)

    async def test_odt_e_pdf_stesso_testo_una_versione(self):
        odt = crea_odt(["Determina n. 1", "Oggetto: lavori"])
        a = await self._scaricamento(odt, "odt")
        # PDF prodotto da quell'ODT: il contenuto si confronta sulla sorgente
        b = await self._scaricamento(pdf(["Determina n. 1", "Oggetto: lavori"]), "pdf", sorgente=odt)
        self.assertEqual(b.id, a.id)
        self.assertEqual(a.formati, ["odt", "pdf"])
        self.assertEqual(V.versione_out(a)["formati"], ["odt", "pdf"])
        # anche senza sorgente il testo del PDF (a capo diversi, niente metadati) è lo stesso
        c = await self._scaricamento(pdf(["Determina n. 1 Oggetto:", "lavori"], "20200101000000"), "pdf")
        self.assertEqual(c.id, a.id)
        # poi salvato nella cartella: la versione (che non aveva un file) prende quel file
        file = self.contratti / "atto.odt"
        file.write_bytes(odt)
        d = await V.registra_versione(self.s, ente_id=self.ente, oggetto="bozza", oggetto_id="b1", contenuto=odt,
                                      nome_file=file.name, percorso=str(file), formato="odt", cartella=self.copie)  # fmt: skip
        self.assertEqual((d.id, d.percorso), (a.id, str(file)))
        self.assertEqual((await V.verifica(d, self.copie)).esito, V.IDENTICO)

    async def test_testo_cambiato_nuova_versione(self):
        a = await self._scaricamento(crea_odt(["Esito: conforme"]), "odt")
        b = await self._scaricamento(crea_odt(["Esito: non conforme"]), "odt")
        self.assertEqual((a.numero, b.numero), (1, 2))
        # di nuovo il testo della versione 1: è un cambiamento rispetto all'ultima, versione 3
        c = await self._scaricamento(crea_odt(["Esito: conforme"]), "odt")
        self.assertEqual(c.numero, 3)
        # testo non estraibile: vale l'impronta dei byte
        self.assertEqual(await V.impronta_del_contenuto(b"dati qualsiasi", "xyz"), V.impronta(b"dati qualsiasi"))

    async def test_impronta_contenuto_delle_versioni_pregresse(self):
        """Versioni registrate prima della colonna: l'impronta del contenuto si ricava dalla copia."""
        odt = crea_odt(["Testo"])
        a = await self._scaricamento(odt, "odt")
        a.impronta_contenuto = None
        await self.s.flush()
        b = await self._scaricamento(pdf(["Testo"]), "pdf", sorgente=odt)
        self.assertEqual(b.id, a.id)
        self.assertIsNotNone(a.impronta_contenuto)

    # --- conservazione delle copie (10 anni) ---

    async def test_pulizia_copie_scadute(self):
        from datetime import datetime

        adesso = datetime(2036, 12, 11, 3, 0)
        vecchia = await self._scrivi("vecchia.odt", crea_odt(["Vecchia"]))
        condivisa_vecchia = await self._scrivi("condivisa.odt", crea_odt(["Condivisa"]))
        recente = await self._scrivi("recente.odt", crea_odt(["Recente"]))
        # una versione recente di un altro atto con gli stessi byte della «condivisa»: stessa copia
        altra = await V.registra_versione(self.s, ente_id=self.ente, oggetto="bozza", oggetto_id="b2",
                                          contenuto=crea_odt(["Condivisa"]), nome_file="c.odt", cartella=self.copie)  # fmt: skip
        self.assertEqual(altra.percorso_copia, condivisa_vecchia.percorso_copia)
        vecchia.created_at = datetime(2026, 1, 1)
        condivisa_vecchia.created_at = datetime(2026, 1, 1)
        recente.created_at = datetime(2030, 1, 1)
        altra.created_at = datetime(2030, 1, 1)
        await self.s.commit()
        self.assertEqual(await V.pulisci_copie(self.s, self.copie, anni=0, adesso=adesso), 0)  # 0 = per sempre
        self.assertEqual(await V.pulisci_copie(self.s, self.copie, anni=10, adesso=adesso), 1)
        await self.s.refresh(vecchia)
        await self.s.refresh(condivisa_vecchia)
        self.assertFalse((self.copie / vecchia.percorso_copia).exists())
        self.assertIsNotNone(vecchia.copia_eliminata_il)
        self.assertEqual(vecchia.sha256, V.impronta(crea_odt(["Vecchia"])))  # la riga resta
        # copia ancora usata da una versione entro i 10 anni: resta
        self.assertTrue((self.copie / condivisa_vecchia.percorso_copia).exists())
        self.assertIsNone(condivisa_vecchia.copia_eliminata_il)
        # il file nella cartella CONTRATTI non si tocca
        self.assertTrue(Path(vecchia.percorso).is_file())
        out = V.versione_out(vecchia)
        self.assertTrue(out["copia_eliminata"])
        self.assertFalse(out["ripristinabile"])
        with self.assertRaises(V.VersioneNonRipristinabile):
            V.leggi_copia(self.copie, vecchia)
        self.assertEqual((await V.verifica(vecchia, self.copie)).esito, V.IDENTICO)  # il file c'è ancora
        # seconda passata: nulla da fare; dopo altri anni anche la condivisa
        self.assertEqual(await V.pulisci_copie(self.s, self.copie, anni=10, adesso=adesso), 0)
        self.assertEqual(await V.pulisci_copie(self.s, self.copie, anni=10, adesso=datetime(2040, 6, 1)), 2)
        await self.s.refresh(altra)
        self.assertIsNotNone(altra.copia_eliminata_il)

    async def test_anni_conservazione(self):
        vecchio = os.environ.pop(V.AMBIENTE_ANNI, None)
        try:
            self.assertEqual(V.anni_conservazione(), 10)
            os.environ[V.AMBIENTE_ANNI] = "0"
            self.assertEqual(V.anni_conservazione(), 0)
            os.environ[V.AMBIENTE_ANNI] = "dieci"
            self.assertEqual(V.anni_conservazione(), 10)
        finally:
            os.environ.pop(V.AMBIENTE_ANNI, None)
            if vecchio is not None:
                os.environ[V.AMBIENTE_ANNI] = vecchio

    # --- cancellate ---

    async def test_cancellate_restano(self):
        await self._scrivi("a.odt", crea_odt(["A"]))
        await self._scrivi("b.odt", crea_odt(["B"]))
        self.assertEqual(await V.segna_cancellate(self.s, self.ente, "bozza", "b1"), 2)
        await self.s.commit()
        elenco = await V.elenco(self.s, self.ente, "bozza", "b1")
        self.assertEqual([v.numero for v in elenco], [2, 1])
        self.assertTrue(all(v.cancellata_il is not None for v in elenco))
        out = V.versione_out(elenco[0])
        self.assertTrue(out["cancellata"])
        self.assertFalse(out["ripristinabile"])
        with self.assertRaises(V.VersioneNonRipristinabile):
            await V.ripristina(self.s, elenco[0], autore_id=None, cartella=self.copie)
        # i numeri non si riusano
        nuova = await self._scrivi("c.odt", crea_odt(["C"]))
        self.assertEqual(nuova.numero, 3)

    async def test_registrazione_sicura(self):
        """Senza la tabella (migrazione non eseguita) il gancio non solleva e la sessione resta usabile."""
        async with self.motore.begin() as c:
            await c.run_sync(lambda conn: VersioneDocumento.__table__.drop(conn))
        await self.s.commit()
        v = await V.registra_versione_sicura(self.s, ente_id=self.ente, oggetto="bozza", oggetto_id="b1",
                                             contenuto=b"x", nome_file="x.odt", cartella=self.copie)  # fmt: skip
        self.assertIsNone(v)
        self.assertEqual(len((await self.s.scalars(select(Ente))).all()), 1)


if __name__ == "__main__":
    unittest.main()
