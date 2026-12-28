"""Prev. incendi nel worker (worker/src/prevenzione_incendi.py): il lunedì dalle 7 un'e-mail con i rinnovi
antincendio in scadenza ai destinatari «Scadenze antincendio» (senza scelte: il gruppo Tecnici), una volta sola;
niente gli altri giorni o senza scadenze.
    cd worker/tests && python test_prevenzione_incendi_worker.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from common import gruppi as G  # noqa: E402
from common.models import Base, Ente, NotificaEmail, User  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.prevenzione_incendi import strategia as S  # noqa: E402
from prevenzione_incendi import LavoriPrevenzioneIncendi  # noqa: E402
from prevenzione_incendi import testo_email as componi_email  # noqa: E402

LUNEDI = datetime(2031, 12, 1, 8, 0)  # lunedì


class EmailScadenze(unittest.TestCase):
    def test_testo(self):
        righe = [{"prossimo_rinnovo": "2031-11-20", "giorni": -11, "sede": "1ABC – Ospedale", "codice": "68.3.B",
                  "num_pos": "123", "descrizione": None},
                 {"prossimo_rinnovo": "2032-02-01", "giorni": 62, "sede": "1ABC – Ospedale", "codice": "74.1.A",
                  "num_pos": None, "descrizione": "Centrale termica"}]  # fmt: skip
        oggetto, testo = componi_email(righe, 180, "https://aura.example.it")
        self.assertIn("1 scaduti, 1 entro 180 giorni", oggetto)
        self.assertIn("20/11/2031 (SCADUTO da 11 giorni): 1ABC – Ospedale – attività 68.3.B, pos. VVF 123", testo)
        self.assertIn("01/02/2032 (tra 62 giorni)", testo)
        self.assertIn("https://aura.example.it/vai/prevenzione-incendi/attivita-soggette/scadenze", testo)

    def test_testo_con_strategia(self):
        legge = {"scadenza": "2032-04-24", "giorni": 145, "tipologia": "Oltre 25 posti letto", "percorso": "Progetto ante 2015",
                 "step": 4, "requisito": "Lavori finiti", "da_verificare": True}  # fmt: skip
        strutture = [{"scadenza": "2031-11-01", "giorni": -30, "struttura": "Ospedale Nord"}]
        oggetto, testo = componi_email([], 180, None, strutture, [legge])
        self.assertIn("1 scaduti, 0 entro 180 giorni", oggetto)
        self.assertNotIn("D.P.R. 151/2011", testo)
        self.assertIn("- 01/11/2031 (SCADUTO da 30 giorni): Ospedale Nord", testo)
        self.assertIn("24/04/2032 (tra 145 giorni): Oltre 25 posti letto, progetto ante 2015, step 4 – Lavori finiti (da verificare)", testo)
        self.assertIn("Prev. incendi → Adeguamento e Riferimenti", testo)
        oggetto, _ = componi_email([], 180, None, [], [legge])
        self.assertIn("scadenze di legge nei prossimi 12 mesi: 1", oggetto)

    def _prova(self, semina, senza_tabelle=False):
        """Testi delle e-mail del lunedì con le righe date da [semina] (sede, attività) → righe da aggiungere."""

        async def principale():
            with tempfile.TemporaryDirectory() as cartella:
                motore = create_async_engine(f"sqlite+aiosqlite:///{cartella}/w.db")
                async with motore.begin() as c:
                    await c.run_sync(Base.metadata.create_all)
                await prova.prepara(motore)
                if senza_tabelle:
                    async with motore.begin() as c:
                        for t in ("pi_incarichi", "pi_interventi", "pi_lotti", "pi_sgsa", "pi_strutture", "pi_scadenze_legge"):
                            await c.execute(text(f"DROP TABLE {t}"))
                fabbrica = async_sessionmaker(motore, expire_on_commit=False)
                async with fabbrica() as db:
                    ente = Ente(codice="prova", nome="Ente di prova", dati_json={}, moduli_json=[],
                                smtp_json={"host": "smtp.example.it", "porta": 587, "mittente": "aura@example.it"})  # fmt: skip
                    db.add(ente)
                    await db.flush()
                    gruppi = await G.assicura_gruppi(db, ente.id)
                    db.add(User(ente_id=ente.id, username="t1", email="t1@example.it", origine="LOCALE", ruoli=[],
                                gruppo_id=gruppi["TECNICI"].id))  # fmt: skip
                    from common.dati_ente.modelli import Sede
                    from common.prevenzione_incendi.modelli import AttivitaPI

                    sede = await db.scalar(select(Sede.id).limit(1))
                    a = AttivitaPI(codice="68.3.B", numero=68, sottoclasse=3, categoria="B", descrizione="Sanità", rinnovo_anni=5)
                    db.add(a)
                    await db.flush()
                    db.add_all(semina(sede, a.id))
                    await db.commit()
                n = await LavoriPrevenzioneIncendi(fabbrica, SimpleNamespace(ente_dati="prova")).controlla(LUNEDI)
                async with fabbrica() as db:
                    testi = list((await db.scalars(select(NotificaEmail.testo))).all())
                await motore.dispose()
                self.assertEqual(n, len(testi))
                return testi

        return asyncio.run(principale())

    @staticmethod
    def _struttura(sede, nome, scadenza, stato="Parzialmente adeguata", **k):
        return S.Struttura(sede_id=sede, denominazione=nome, tipologia=S.OSPEDALE, stato=stato, prossima_scadenza=scadenza, **k)

    @staticmethod
    def _legge(step, scadenza, **k):
        return S.ScadenzaLegge(tipologia=S.OSPEDALE, percorso="Tutti", step=step, scadenza=scadenza, **k)

    def test_strutture_e_scadenze_di_legge(self):
        from common.prevenzione_incendi.modelli import SedeAttivitaPI

        testi = self._prova(lambda sede, a: [
            SedeAttivitaPI(sede_id=sede, attivita_id=a, numero=68, stato="attiva", prossimo_rinnovo=date(2032, 3, 1)),
            self._struttura(sede, "Già fra le attività", date(2032, 3, 1)),
            self._struttura(sede, "Ospedale Nord", date(2032, 2, 1)),
            self._struttura(sede, "Oltre la soglia", date(2032, 9, 1)),
            self._struttura(sede, "Chiusa", date(2032, 2, 1), valido_al=date(2031, 1, 1)),
            self._legge(1, date(2031, 11, 1)), self._legge(2, date(2032, 10, 1)), self._legge(3, date(2033, 10, 1)),
        ])  # fmt: skip
        self.assertEqual(len(testi), 1)
        self.assertIn("01/03/2032", testi[0])
        self.assertIn("Ospedale Nord", testi[0])
        for assente in ("Già fra le attività", "Oltre la soglia", "Chiusa", "step 1", "step 3"):
            self.assertNotIn(assente, testi[0])
        self.assertIn("step 2", testi[0])

    def test_solo_scadenze_di_legge(self):
        """Da sole fanno partire l'e-mail solo se c'è una struttura da adeguare."""

        def legge():
            return self._legge(3, date(2032, 4, 24))

        self.assertEqual(self._prova(lambda sede, a: [legge()]), [])
        self.assertEqual(self._prova(lambda sede, a: [legge(), self._struttura(sede, "A posto", None, stato="Adeguata")]), [])
        testi = self._prova(lambda sede, a: [legge(), self._struttura(sede, "Da adeguare", None)])
        self.assertEqual(len(testi), 1)
        self.assertIn("24/04/2032", testi[0])

    def test_senza_la_migrazione(self):
        """Tabelle della strategia assenti: l'e-mail dei rinnovi parte lo stesso."""
        from common.prevenzione_incendi.modelli import SedeAttivitaPI

        testi = self._prova(lambda sede, a: [
            SedeAttivitaPI(sede_id=sede, attivita_id=a, numero=68, stato="attiva", prossimo_rinnovo=date(2032, 3, 1))],
            senza_tabelle=True)  # fmt: skip
        self.assertEqual(len(testi), 1)
        self.assertIn("68.3.B", testi[0])

    def test_lunedi_una_volta(self):
        async def principale():
            cartella = tempfile.TemporaryDirectory()
            motore = create_async_engine(f"sqlite+aiosqlite:///{cartella.name}/w.db")
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            fabbrica = async_sessionmaker(motore, expire_on_commit=False)
            async with fabbrica() as db:
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[],
                            smtp_json={"host": "smtp.example.it", "porta": 587, "mittente": "aura@example.it"})  # fmt: skip
                db.add(ente)
                await db.flush()
                gruppi = await G.assicura_gruppi(db, ente.id)
                db.add(User(ente_id=ente.id, username="t1", email="t1@example.it", origine="LOCALE", ruoli=[],
                            gruppo_id=gruppi["TECNICI"].id))  # fmt: skip
                from common.dati_ente.modelli import Sede
                from common.prevenzione_incendi.modelli import AttivitaPI, SedeAttivitaPI

                sede = (await db.scalars(select(Sede).limit(1))).first()
                a = AttivitaPI(codice="68.3.B", numero=68, sottoclasse=3, categoria="B", descrizione="Sanità", rinnovo_anni=5)
                db.add(a)
                await db.flush()
                db.add(SedeAttivitaPI(sede_id=sede.id, attivita_id=a.id, numero=68, stato="attiva",
                                      prossimo_rinnovo=date(2032, 3, 1)))  # fmt: skip
                await db.commit()
            lavori = LavoriPrevenzioneIncendi(fabbrica, SimpleNamespace(ente_dati="ausl"))
            self.assertEqual(await lavori.controlla(datetime(2031, 12, 2, 8, 0)), 0)  # martedì
            self.assertEqual(await lavori.controlla(datetime(2031, 12, 1, 6, 0)), 0)  # lunedì prima delle 7
            self.assertEqual(await lavori.controlla(LUNEDI), 1)
            self.assertEqual(await lavori.controlla(LUNEDI.replace(hour=9)), 0)  # già fatto oggi
            async with fabbrica() as db:
                email = (await db.scalars(select(NotificaEmail))).all()
                self.assertEqual([e.destinatario for e in email], ["t1@example.it"])
                self.assertIn("68.3.B", email[0].testo)
            # più di 180 giorni prima: niente
            lavori2 = LavoriPrevenzioneIncendi(fabbrica, SimpleNamespace(ente_dati="ausl"))
            self.assertEqual(await lavori2.controlla(datetime(2031, 6, 2, 8, 0)), 0)
            await motore.dispose()
            cartella.cleanup()

        asyncio.run(principale())


if __name__ == "__main__":
    unittest.main()
