"""Tipi di ruolo (common/contratti/tipi_ruolo.py): normalizzazione, unione della tabella `tipi_ruolo`
dell'archivio con i valori di `ruoli.tipo_ruolo` e l'elenco di riferimento, importazione nelle
colonne trovate nello schema reale (anche created_at NOT NULL e nomi_bitrix)."""

import asyncio
import unittest

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from common.contratti import tipi_ruolo as tr

RUOLI = "CREATE TABLE ruoli (id INTEGER PRIMARY KEY, bitrix_id INTEGER, titolo VARCHAR(255), tipo_ruolo VARCHAR(100))"


class Testi(unittest.TestCase):
    def test_pulisci_e_chiave(self):
        self.assertEqual(tr.pulisci("  direttore\u00a0 dei   lavori "), "Direttore dei lavori")
        self.assertEqual(tr.chiave("D.L."), tr.chiave("dl"))
        self.assertEqual(tr.chiave("Direttore dell’esecuzione"), tr.chiave("direttore dell'esecuzione"))

    def test_alias(self):
        self.assertEqual(tr.leggi_alias('["DL", " Direttore lavori "]'), ["DL", "Direttore lavori"])
        self.assertEqual(tr.leggi_alias("DL; Direzione lavori\nD.L."), ["DL", "Direzione lavori", "D.L."])
        self.assertEqual(tr.leggi_alias(None), [])

    def test_sigla(self):
        usate = {"dll"}
        self.assertEqual(tr.sigla_da_nome("Responsabile della sicurezza del cantiere", usate), "RSC")
        self.assertEqual(tr.sigla_da_nome("Rilievo sismico certificato", usate), "RSC2")

    def test_riferimento_senza_doppioni(self):
        chiavi = [tr.chiave(r.codice) for r in tr.RIFERIMENTO] + [tr.chiave(r.nome) for r in tr.RIFERIMENTO]
        self.assertEqual(len(chiavi), len(set(chiavi)))
        self.assertTrue(all(r.fonte for r in tr.RIFERIMENTO))
        # gli 8 tipi iniziali del piano (D74)
        self.assertTrue({"IMP", "RUP", "DLL", "DEC", "CSE", "CSP", "PROG", "COLL"} <= {r.codice for r in tr.RIFERIMENTO})

    def test_unisci(self):
        archivio = [tr.Voce("Direttore dei lavori", "DLL", ["DL"], id=7)]
        ruoli = {tr.chiave("D.L."): ("D.L.", 2), tr.chiave("direttore dei lavori"): ("direttore dei lavori", 3),
                 tr.chiave("Direttore dell'esecuzione"): ("Direttore dell'esecuzione", 1),
                 tr.chiave("Geologo"): ("Geologo", 4)}
        voci = tr.unisci(archivio, ruoli)
        dl = next(v for v in voci if v.codice == "DLL")
        self.assertEqual((dl.dove, dl.ruoli, dl.id), ("archivio", 5, 7))
        dec = next(v for v in voci if v.codice == "DEC")
        self.assertEqual((dec.dove, dec.ruoli), ("riferimento", 1))
        geologo = next(v for v in voci if v.nome == "Geologo")
        self.assertEqual((geologo.dove, geologo.ruoli), ("ruoli", 4))
        self.assertEqual(sum(1 for v in voci if v.dove == "riferimento"), len(tr.RIFERIMENTO) - 1)
        nuove = tr.da_importare(voci)
        self.assertNotIn("DLL", [v.codice for v in nuove])
        self.assertEqual(next(v for v in nuove if v.nome == "Geologo").codice, "G")


class SuDatabase(unittest.TestCase):
    def _prova(self, ddl: str | None, corpo):
        async def esegui():
            motore = create_async_engine("sqlite+aiosqlite:///:memory:")
            async with motore.begin() as c:
                await c.execute(text(RUOLI))
                await c.execute(text("INSERT INTO ruoli VALUES (1, 1, 'a', 'Direttore dei lavori'), "
                                     "(2, 2, 'b', ' direttore  dei lavori'), (3, 3, 'c', 'Geologo'), (4, 4, 'd', NULL)"))
                if ddl:
                    for istruzione in ddl.split(";"):
                        await c.execute(text(istruzione))
            async with AsyncSession(motore) as s:
                await corpo(s)
            await motore.dispose()

        asyncio.run(esegui())

    def test_senza_tabella(self):
        async def corpo(s):
            voci, sch = await tr.elenco(s)
            self.assertIsNone(sch)
            self.assertEqual(next(v for v in voci if v.codice == "DLL").ruoli, 2)
            self.assertIn("Geologo", tr.nomi(voci))
            with self.assertRaises(tr.ErroreImportazione):
                tr.controlla(sch)

        self._prova(None, corpo)

    def test_importa_con_colonne_tabella_dei_dati(self):
        ddl = ("CREATE TABLE tipi_ruolo (id INTEGER PRIMARY KEY AUTOINCREMENT, codice VARCHAR(20), "
               "denominazione VARCHAR(255), nomi_bitrix TEXT, fonte VARCHAR(30), created_at DATETIME NOT NULL, "
               "updated_at DATETIME NOT NULL, sort INTEGER);"
               "INSERT INTO tipi_ruolo (codice, denominazione, nomi_bitrix, created_at, updated_at, sort) "
               "VALUES ('DLL', 'Direttore lavori', 'Direttore dei lavori', '2026-10-18', '2026-10-18', 4)")

        async def corpo(s):
            voci, sch = await tr.elenco(s)
            self.assertEqual(sch.descrivi()["nome"], "denominazione")
            dl = next(v for v in voci if v.dove == "archivio")
            self.assertEqual((dl.codice, dl.ruoli), ("DLL", 2))
            nuove = tr.da_importare(voci)
            self.assertEqual(len(nuove), len(tr.RIFERIMENTO) - 1 + 1)  # più Geologo
            self.assertEqual(await tr.importa(s, sch, nuove, "admin"), len(nuove))
            await s.commit()
            righe = (await s.execute(text("SELECT codice, denominazione, fonte, created_at, sort FROM tipi_ruolo "
                                          "ORDER BY id"))).all()
            self.assertEqual(len(righe), len(nuove) + 1)
            self.assertTrue(all(r[3] is not None for r in righe))
            self.assertEqual(righe[1][4], 5)
            self.assertEqual(len(righe[1][2]), 30)  # fonte troncata alla lunghezza della colonna
            # rieseguita: nulla da aggiungere
            voci, sch = await tr.elenco(s)
            self.assertEqual(tr.da_importare(voci), [])
            self.assertIn("Geologo", tr.nomi(voci))

        self._prova(ddl, corpo)

    def test_colonna_obbligatoria_sconosciuta(self):
        ddl = "CREATE TABLE tipi_ruolo (id INTEGER PRIMARY KEY, nome VARCHAR(50), colore VARCHAR(10) NOT NULL)"

        async def corpo(s):
            _, sch = await tr.elenco(s)
            with self.assertRaisesRegex(tr.ErroreImportazione, "colore"):
                tr.controlla(sch)

        self._prova(ddl, corpo)


if __name__ == "__main__":
    unittest.main()
