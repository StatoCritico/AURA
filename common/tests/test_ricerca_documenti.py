"""A2 - ricerca nel testo dei documenti accessibili (common/testi_documenti.py, common/ricerca_documenti.py).

Cartella CONTRATTI temporanea con i contratti del campione di NocoBase (common/nocobase/prova.py:
1, 2, 4 di Paolo Bianco, 5 di Luca Soprani), converter finto: indicizzazione (file temporanei e di
sistema esclusi, pagine, scansioni = ocr_incompleto, formati non leggibili, errori definitivi e
temporanei), file cambiati, tolti e toccati senza cambiare contenuto, atti di AURA, permessi per
gruppo, copertura, caratteri speciali, ambiti, paginazione, estratti per l'assistente.
    python -m unittest common.tests.test_ricerca_documenti
"""

from __future__ import annotations

import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from common import gruppi as G
from common import ricerca_documenti as rd
from common import testi_documenti as td
from common.documenti import PAGINE_SCANSIONATE, DocumentiError
from common.models import Base, Bozza, Ente, Fase, TestoDocumento, User
from common.nocobase import prova

PAOLO = "paolo.bianco@auslromagna.it"
C1 = "25/L/25L07_DV_CaldaiaRiccione"  # contratto 1, RUP Paolo
C4 = "23/I/23I34_BB_DLCaldaia"  # contratto 4, RUP Paolo
C5 = "26/L/26L19_XX_Antincendio"  # contratto 5, RUP Luca (cartella ricavata: percorso_cartella vuoto)


class ConverterFinto:
    """Come il converter: il contenuto è il «Markdown» (le pagine separate da \\f restano tali);
    SCAN = pagine scansionate, ERR = errore definitivo, GIU = converter non raggiungibile."""

    def __init__(self):
        self.chiamate: list[str] = []

    async def markdown(self, contenuto: bytes, nome_file: str, blocca_scansioni: bool = False,
                       pagine_separate: bool = False) -> str:  # fmt: skip
        self.chiamate.append(nome_file)
        if contenuto.startswith(b"SCAN"):
            raise DocumentiError("Pagine scansionate", 422, PAGINE_SCANSIONATE)
        if contenuto.startswith(b"ERR"):
            raise DocumentiError("File danneggiato", 422)
        if contenuto.startswith(b"GIU"):
            raise DocumentiError("Servizio documenti non raggiungibile")
        testo = contenuto.decode()
        return testo if pagine_separate else testo.replace("\f", "\n\n")


def scrivi(radice: Path, relativo: str, contenuto: bytes | str) -> Path:
    p = radice / relativo
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(contenuto.encode() if isinstance(contenuto, str) else contenuto)
    return p


def crea_archivio(radice: Path) -> None:
    """File di prova nelle cartelle dei contratti 1, 4, 5 (e file da ignorare)."""
    scrivi(radice, f"{C1}/09_Atto/Determina a contrarre.pdf",
           "Determinazione a contrarre\fArt. 5 - Penali\nPenale giornaliera pari all'1 per mille\fFirmato")
    scrivi(radice, f"{C1}/11_Contratto/Contratto.docx", "Contratto d'appalto: garanzia definitiva del 10%")
    scrivi(radice, f"{C1}/11_Contratto/note.txt",
           'Nota con caratteri speciali: 100% "garanzia" _x_ art. 5\\comma <<< fine >>> e l\'apostrofo')
    scrivi(radice, f"{C1}/11_Contratto/~$Contratto.docx", "temporaneo di Word")
    scrivi(radice, f"{C1}/11_Contratto/.~lock.Contratto.docx#", "lock di LibreOffice")
    scrivi(radice, f"{C1}/Thumbs.db", b"\x00\x01")
    scrivi(radice, f"{C1}/09_Atto/Verbale firmato.pdf", "SCAN immagine")
    scrivi(radice, f"{C1}/09_Atto/foto cantiere.jpg", b"\xff\xd8\xff")
    scrivi(radice, f"{C1}/21_Progetto/tavola.dwg", b"AC1027")
    scrivi(radice, f"{C1}/21_Progetto/danneggiato.pdf", "ERR")
    scrivi(radice, f"{C1}/leggimi.md", "File nella cartella del contratto, fuori dalle fasi: penale")
    scrivi(radice, f"{C4}/01_Istruttoria/relazione.txt", "Relazione del direttore dei lavori: penale non applicata")
    scrivi(radice, f"{C5}/05_Gara/bando.txt", "Bando di gara antincendio: penale dello 0,3 per mille")


class Ambiente(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.radice = Path(self.cartella.name) / "CONTRATTI"
        self.radice.mkdir()
        vecchia = os.environ.get("AURA_ARCHIVIO_CONTRATTI")
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(self.radice)
        self.addCleanup(lambda: os.environ.__setitem__("AURA_ARCHIVIO_CONTRATTI", vecchia) if vecchia
                        else os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None))  # fmt: skip
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.cartella.name}/prova.db")
        async with self.motore.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        await prova.prepara(self.motore)
        self.fabbrica = async_sessionmaker(self.motore, expire_on_commit=False)
        async with self.fabbrica() as db:
            ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[])
            db.add(ente)
            await db.flush()
            self.ente_id = ente.id
            gruppi = await G.assicura_gruppi(db, ente.id)
            self.utenti = {}
            for username, gruppo, email in (("admin", "ADMIN", None), ("amministrativo", "AMMINISTRATIVI", None),
                                            ("paolo", "RUP", PAOLO.upper()), ("luca.soprani", "TECNICI", None),
                                            ("tecnico", "TECNICI", None), ("rupx", "RUP", "nessuno@auslromagna.it")):  # fmt: skip
                u = User(ente_id=ente.id, username=username, origine="LOCALE", email=email)
                G.assegna(u, gruppi[gruppo])
                db.add(u)
                self.utenti[username] = u
            db.add(Fase(id="fase-09", ente_id=ente.id, codice="09", nome="Atto", nome_sottocartella="09_Atto"))
            await db.commit()
        self.converter = ConverterFinto()
        self.indicizzatore = td.Indicizzatore(self.fabbrica, self.fabbrica, self.converter, td.Impostazioni(),
                                              nocobase_ente="ausl")  # fmt: skip

    async def asyncTearDown(self):
        await self.motore.dispose()

    async def bozza(self, autore: str, testo: str, contratto: str | None = None, oggetto: str = "Atto di prova") -> str:
        async with self.fabbrica() as db:
            b = Bozza(ente_id=self.ente_id, owner_id=self.utenti[autore].id, modello_id="m", tipologia_atto="DD",
                      contratto_id=contratto, fase_id="fase-09", oggetto=oggetto, contenuto_testo=testo)  # fmt: skip
            db.add(b)
            await db.commit()
            return b.id

    async def permessi(self, username: str) -> rd.Permessi:
        async with self.fabbrica() as db:
            return await rd.permessi(db, db, self.utenti[username], self.ente_id)

    async def cerca(self, username: str, testo: str, ambito: rd.Ambito | None = None, **opzioni) -> dict:
        p = await self.permessi(username)
        async with self.fabbrica() as db:
            return await rd.cerca(db, p, testo, ambito, **opzioni)

    async def righe(self) -> dict[str, TestoDocumento]:
        async with self.fabbrica() as db:
            return {r.percorso or r.bozza_id: r for r in (await db.scalars(select(TestoDocumento))).all()}

    def nomi(self, risposta: dict) -> set[str]:
        return {r["nome"] for r in risposta["risultati"]}


class Indicizzazione(Ambiente):
    async def test_giro_dalla_cartella(self):
        crea_archivio(self.radice)
        esiti = await self.indicizzatore.giro()
        self.assertEqual(esiti["nuovi"], 10)  # file temporanei e di sistema esclusi
        righe = await self.righe()
        self.assertNotIn(f"{C1}/11_Contratto/~$Contratto.docx", righe)
        self.assertNotIn(f"{C1}/Thumbs.db", righe)
        stato = {Path(k).name: r.stato for k, r in righe.items()}
        self.assertEqual(stato["Determina a contrarre.pdf"], td.INDICIZZATO)
        self.assertEqual(stato["note.txt"], td.INDICIZZATO)
        self.assertEqual(stato["Verbale firmato.pdf"], td.OCR_INCOMPLETO)
        self.assertEqual(stato["foto cantiere.jpg"], td.OCR_INCOMPLETO)
        self.assertEqual(stato["tavola.dwg"], td.ESCLUSO)
        self.assertEqual(stato["danneggiato.pdf"], td.FALLITO)
        determina = righe[f"{C1}/09_Atto/Determina a contrarre.pdf"]
        self.assertEqual((determina.contratto_id, determina.fase), ("1", "09_Atto"))
        self.assertEqual([s["pagina"] for s in determina.sezioni], [1, 2, 3])
        self.assertEqual(len(determina.sha256), 64)
        self.assertIsNone(righe[f"{C1}/leggimi.md"].fase)  # fuori dalle cartelle di fase
        self.assertEqual(righe[f"{C5}/05_Gara/bando.txt"].contratto_id, "5")  # cartella ricavata dal codice
        # il converter riceve solo i formati che legge (non txt/md, immagini, dwg)
        self.assertEqual(sorted(self.converter.chiamate),
                         ["Contratto.docx", "Determina a contrarre.pdf", "Verbale firmato.pdf", "danneggiato.pdf"])

    async def test_file_cambiati_toccati_e_tolti(self):
        crea_archivio(self.radice)
        await self.indicizzatore.giro()
        nota = self.radice / C1 / "11_Contratto" / "note.txt"
        nota.write_text("Testo nuovo: clausola di revisione prezzi")
        os.utime(nota, (1_900_000_000, 1_900_000_000))
        # stesso contenuto, data cambiata: nessuna nuova lettura
        determina = self.radice / C1 / "09_Atto" / "Determina a contrarre.pdf"
        os.utime(determina, (1_900_000_000, 1_900_000_000))
        (self.radice / C4 / "01_Istruttoria" / "relazione.txt").unlink()
        self.converter.chiamate.clear()
        esiti = await self.indicizzatore.allinea_contratti(self.ente_id)
        self.assertEqual((esiti["cambiati"], esiti["tolti"]), (2, 1))
        righe = await self.righe()
        self.assertEqual(righe[f"{C1}/11_Contratto/note.txt"].stato, td.IN_ATTESA)
        self.assertEqual(await self.indicizzatore.estrai_in_attesa(), 2)
        righe = await self.righe()
        self.assertEqual(righe[f"{C1}/11_Contratto/note.txt"].stato, td.INDICIZZATO)
        self.assertEqual(righe[f"{C1}/09_Atto/Determina a contrarre.pdf"].stato, td.INDICIZZATO)
        self.assertEqual(self.converter.chiamate, [])  # la determina non si rilegge: stessa impronta
        self.assertNotIn(f"{C4}/01_Istruttoria/relazione.txt", righe)
        self.assertEqual(self.nomi(await self.cerca("admin", "revisione prezzi")), {"note.txt"})
        self.assertEqual(self.nomi(await self.cerca("admin", "caratteri speciali")), set())

    async def test_cartella_non_montata_non_cancella(self):
        crea_archivio(self.radice)
        await self.indicizzatore.giro()
        prima = len(await self.righe())
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(self.radice / "non_montata")
        await self.indicizzatore.giro()
        self.assertEqual(len(await self.righe()), prima)

    async def test_errori_temporanei_e_limite(self):
        scrivi(self.radice, f"{C1}/09_Atto/a.pdf", "GIU")
        scrivi(self.radice, f"{C1}/09_Atto/grande.pdf", "x" * 3000)
        self.indicizzatore.impostazioni = td.Impostazioni(max_mb=0.002)
        await self.indicizzatore.giro()
        righe = await self.righe()
        self.assertEqual(righe[f"{C1}/09_Atto/grande.pdf"].stato, td.TROPPO_GRANDE)
        a = righe[f"{C1}/09_Atto/a.pdf"]
        self.assertEqual((a.stato, a.tentativi), (td.IN_ATTESA, 1))
        for _ in range(2):
            await self.indicizzatore.estrai_in_attesa()
        self.assertEqual((await self.righe())[f"{C1}/09_Atto/a.pdf"].stato, td.FALLITO)

    async def test_testo_troncato(self):
        scrivi(self.radice, f"{C1}/09_Atto/lungo.txt", "a" * 1500 + " fine")
        self.indicizzatore.impostazioni = td.Impostazioni(max_caratteri=1000)
        await self.indicizzatore.giro()
        r = (await self.righe())[f"{C1}/09_Atto/lungo.txt"]
        self.assertEqual((r.stato, r.caratteri), (td.INDICIZZATO, 1000))
        self.assertIn("troncato", r.errore)
        c = await self.cerca_copertura("admin", rd.Ambito.da_valori(contratto_id="1"))
        self.assertEqual(c["parziali"], 1)
        self.assertFalse(c["completa"])

    async def cerca_copertura(self, username, ambito=None):
        p = await self.permessi(username)
        async with self.fabbrica() as db:
            return await rd.copertura(db, p, ambito)

    async def test_ocr_del_rag_se_attivo(self):
        scrivi(self.radice, f"{C1}/09_Atto/Verbale firmato.pdf", "SCAN immagine")
        scrivi(self.radice, f"{C1}/09_Atto/foto.png", b"\x89PNG")
        self.indicizzatore.impostazioni = td.Impostazioni(ocr_rag=True)

        async def pagine(rag, contenuto, nome, *, timeout):
            return ["Verbale di consegna", "dei lavori sotto riserva"]

        with mock.patch("common.scansioni.pagine_dal_rag", pagine):
            await self.indicizzatore.giro()
        righe = await self.righe()
        self.assertEqual(righe[f"{C1}/09_Atto/Verbale firmato.pdf"].stato, td.INDICIZZATO)
        self.assertEqual(righe[f"{C1}/09_Atto/foto.png"].stato, td.INDICIZZATO)
        r = await self.cerca("admin", "sotto riserva")
        self.assertEqual({x["pagina"] for x in r["risultati"]}, {2})

    async def test_atti_di_aura(self):
        bid = await self.bozza("tecnico", "Si applica la penale giornaliera prevista dal contratto.", contratto="1")
        await self.indicizzatore.giro()
        r = (await self.righe())[bid]
        self.assertEqual((r.origine, r.stato, r.contratto_id, r.fase), (td.ORIGINE_ATTO, td.INDICIZZATO, "1", "09_Atto"))
        async with self.fabbrica() as db:
            await db.execute(update(Bozza).where(Bozza.id == bid).values(contenuto_testo="Testo rivisto: proroga"))
            await db.commit()
        await self.indicizzatore.giro()
        self.assertEqual(self.nomi(await self.cerca("admin", "proroga")), {"Atto di prova"})
        async with self.fabbrica() as db:
            await db.delete(await db.get(Bozza, bid))
            await db.commit()
        await self.indicizzatore.giro()
        self.assertNotIn(bid, await self.righe())

    def test_elenco_con_applicativi_dentro_l_accordo_quadro(self):
        radice = Path(self.cartella.name) / "AQ"
        scrivi(radice, "AQ03_Opere/01_Istruttoria/aq.txt", "accordo")
        scrivi(radice, "AQ03_Opere/AQ03CA08_Lotto/09_Atto/ca.txt", "applicativo")
        scrivi(radice, "AQ03_Opere/#recycle/vecchio.txt", "cestino")
        elenco = td.elenca_file(radice, {"2": "AQ03_Opere", "3": "AQ03_Opere/AQ03CA08_Lotto"})
        visti = {(f.contratto_id, f.fase, f.nome) for f in elenco.file}
        self.assertEqual(visti, {("2", "01_Istruttoria", "aq.txt"), ("3", "09_Atto", "ca.txt")})

    def test_pagine_e_impostazioni(self):
        testo, sezioni = td.da_markdown("uno\fdue\n\ftre", "pdf")
        self.assertEqual(testo, "uno\n\ndue\n\ntre")
        self.assertEqual([td.pagina_di(sezioni, testo.index(x)) for x in ("uno", "due", "tre")], [1, 2, 3])
        self.assertEqual(td.da_markdown("a\fb", "docx"), ("a\n\nb", None))
        imp = td.Impostazioni.da_ambiente({"RICERCA_DOCUMENTI_MAX_FILE": "5", "RICERCA_DOCUMENTI_OCR_RAG": "sì",
                                           "RICERCA_DOCUMENTI_INTERVALLO_MINUTI": "x"})  # fmt: skip
        self.assertEqual((imp.max_file, imp.ocr_rag, imp.intervallo_minuti), (5, True, 10))
        for nome in ("~$a.docx", ".~lock.a#", "Thumbs.db", "desktop.ini", "a.tmp", ".DS_Store"):
            self.assertTrue(td.da_ignorare(nome), nome)
        self.assertFalse(td.da_ignorare("Determina.pdf"))


class Ricerca(Ambiente):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        crea_archivio(self.radice)
        self.atto_tecnico = await self.bozza("tecnico", "Atto libero del tecnico: penale per ritardo", oggetto="Atto libero")
        self.atto_paolo_c5 = await self.bozza("paolo", "Atto di Paolo sul contratto 5: penale", contratto="5",
                                              oggetto="Atto di Paolo")  # fmt: skip
        self.atto_paolo_libero = await self.bozza("paolo", "Atto libero di Paolo: penale", oggetto="Libero di Paolo")
        await self.indicizzatore.giro()

    async def test_permessi_per_gruppo(self):
        tutti = {"Determina a contrarre.pdf", "leggimi.md", "relazione.txt", "bando.txt", "Atto libero",
                 "Atto di Paolo", "Libero di Paolo"}  # fmt: skip
        for utente in ("admin", "amministrativo"):
            self.assertEqual(self.nomi(await self.cerca(utente, "penal")), tutti, utente)
        # RUP: file e atti dei suoi contratti (1, 2, 4) e i propri atti senza contratto
        self.assertEqual(self.nomi(await self.cerca("paolo", "penal")),
                         {"Determina a contrarre.pdf", "leggimi.md", "relazione.txt", "Libero di Paolo"})
        # RUP per username (Tecnici): il contratto 5, compreso l'atto di Paolo
        self.assertEqual(self.nomi(await self.cerca("luca.soprani", "penal")), {"bando.txt", "Atto di Paolo"})
        # altri gruppi e RUP non in tabella: solo i propri atti
        self.assertEqual(self.nomi(await self.cerca("tecnico", "penal")), {"Atto libero"})
        self.assertEqual(self.nomi(await self.cerca("rupx", "penal")), set())
        # un documento fuori dai permessi non si apre nemmeno chiedendolo per id
        righe = await self.righe()
        bando = righe[f"{C5}/05_Gara/bando.txt"].id
        p = await self.permessi("paolo")
        async with self.fabbrica() as db:
            self.assertIsNone(await rd.testo_documento(db, p, bando))
            r = await rd.cerca(db, p, "penale", rd.Ambito.da_valori(documento_id=bando))
        self.assertEqual(r["risultati"], [])
        self.assertEqual(r["copertura"]["totale"], 0)

    async def test_estratto_pagina_e_scostamento(self):
        r = await self.cerca("admin", "PENALE GIORNALIERA", rd.Ambito.da_valori(contratto_id="1"))
        [d] = r["risultati"]
        self.assertEqual((d["nome"], d["pagina"], d["fase"]), ("Determina a contrarre.pdf", 2, "09_Atto"))
        async with self.fabbrica() as db:
            testo = await db.scalar(select(TestoDocumento.testo).where(TestoDocumento.id == d["id"]))
        self.assertEqual(testo[d["inizio"]:d["fine"]], "Penale giornaliera")
        a, b = d["evidenza"]
        self.assertEqual(d["estratto"][a:b], "Penale giornaliera")
        p = await self.permessi("admin")
        async with self.fabbrica() as db:
            pagina = await rd.testo_documento(db, p, d["id"], pagina=2)
        self.assertEqual(pagina["pagine"], 3)
        self.assertTrue(pagina["testo"].startswith("Art. 5 - Penali"))
        self.assertEqual(pagina["inizio"], testo.index("Art. 5"))

    async def test_caratteri_speciali_letterali(self):
        for cercato in ('100% "garanzia"', "_x_", "art. 5\\comma", "<<< fine >>>", "l'apostrofo", "% \"gar"):
            r = await self.cerca("admin", cercato)
            self.assertEqual(self.nomi(r), {"note.txt"}, cercato)
        # % e _ non sono caratteri jolly
        self.assertEqual(self.nomi(await self.cerca("admin", "1_0%")), set())
        self.assertEqual(self.nomi(await self.cerca("admin", "garanzia%")), set())
        self.assertEqual(self.nomi(await self.cerca("admin", "garanzia")), {"note.txt", "Contratto.docx"})

    async def test_validazione_ambiti_e_paginazione(self):
        for errato in ("", " ", "a", "x" * 501):
            with self.assertRaises(rd.RicercaNonValida):
                await self.cerca("admin", errato)
        with self.assertRaises(rd.RicercaNonValida):
            await self.cerca("admin", "penale", limite=21)
        with self.assertRaises(rd.RicercaNonValida):
            rd.Ambito.da_valori("fase", contratto_id="1")
        self.assertEqual(self.nomi(await self.cerca("admin", "penal", rd.Ambito.da_valori(contratto_id="1", fase="09"))),
                         {"Determina a contrarre.pdf"})  # fmt: skip
        self.assertEqual(self.nomi(await self.cerca("admin", "penal", rd.Ambito("atti"))),
                         {"Atto libero", "Atto di Paolo", "Libero di Paolo"})  # fmt: skip
        visti, offset, pagine = [], 0, 0
        while offset is not None:
            r = await self.cerca("admin", "penal", offset=offset, limite=3)
            visti += [x["id"] for x in r["risultati"]]
            offset, pagine = r["prossimo"], pagine + 1
        self.assertEqual((len(visti), len(set(visti)), pagine), (7, 7, 3))

    async def test_copertura(self):
        c = (await self.cerca("admin", "penale", rd.Ambito.da_valori(contratto_id="1")))["copertura"]
        self.assertEqual({k: c[k] for k in ("totale", "indicizzati", "ocr_incompleto", "esclusi", "falliti", "in_attesa")},
                         {"totale": 8, "indicizzati": 4, "ocr_incompleto": 2, "esclusi": 1, "falliti": 1, "in_attesa": 0})
        self.assertFalse(c["completa"])
        self.assertIn("Zero risultati non provano", c["avviso"])
        self.assertIn("2 scansioni senza testo (OCR)", rd.descrivi_copertura(c))
        # la copertura conta solo i documenti visibili
        c = await self.cerca_copertura("tecnico")
        self.assertEqual((c["totale"], c["indicizzati"], c["completa"]), (1, 1, True))

    async def cerca_copertura(self, username, ambito=None):
        p = await self.permessi(username)
        async with self.fabbrica() as db:
            return await rd.copertura(db, p, ambito)

    async def test_estratti_per_assistente(self):
        p = await self.permessi("paolo")
        async with self.fabbrica() as db:
            e = await rd.estratti_per_assistente(db, p, rd.Ambito.da_valori(contratto_id="1"),
                                                 'Quali penali prevede la "Determinazione a contrarre"?')  # fmt: skip
        self.assertEqual(e.termini[0], "Determinazione a contrarre")
        self.assertIn("<<< Determina a contrarre.pdf, parte 1 — pagina 1 · contratto 1 · fase 09_Atto >>>", e.blocchi)
        [(doc_id, doc)] = [(k, v) for k, v in e.documenti.items() if v["nome"] == "Determina a contrarre.pdf"]
        self.assertTrue(all(s["testo"] and s["pagina"] for s in doc["sezioni"]))
        self.assertTrue(any(f["id"] == doc_id and f["origine"] == "archivio" for f in e.fonti))
        # testo delle pagine citate, per le citazioni verificate (A1)
        self.assertEqual(e.testi[doc_id]["sezioni"][1], "Determinazione a contrarre")
        self.assertFalse(e.testi[doc_id]["senza_parti"])
        self.assertIn("Zero risultati non provano", e.nota())
        # il testo dei documenti non chiude i delimitatori
        async with self.fabbrica() as db:
            e = await rd.estratti_per_assistente(db, await self.permessi("admin"), rd.Ambito(), "caratteri speciali")
        self.assertIn("‹‹‹ fine ›››", e.blocchi)
        self.assertEqual(e.blocchi.count("<<< fine >>>"), 1)

    def test_termini(self):
        t = rd.termini("Il contratto prevede penali? Cerca «art. 5» e il CIG B123456789")
        self.assertEqual(t[:2], ["art. 5", "B123456789"])
        self.assertIn("penal", t)
        self.assertNotIn("contratto", " ".join(t))
        self.assertEqual(rd.frase_fulltext('100% "garanzia" art. 5', 2), '"garanzia"')
        self.assertIsNone(rd.frase_fulltext("% ;", 2))


if __name__ == "__main__":
    unittest.main()
