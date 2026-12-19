"""Aggiornamento notturno con gli avvisi a chi usa la norma (progettazione/aura_monitoraggio.md):
normattiva-sync su SQLite con un client Normattiva finto. Un articolo cambiato produce la modifica
(testo prima e dopo) e UN avviso per persona: all'autore delle bozze che lo citano (riferimenti
dichiarati o trovati dall'ultima verifica), al RUP del contratto e al suo assistente, con le differenze; niente per chi
ha tolto la preferenza, per le bozze di contratti chiusi e al giro successivo senza modifiche.
    cd normattiva-sync/tests && python test_avvisi_sync.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "normattiva-sync" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from common.models import (  # noqa: E402
    Base, Bozza, Ente, NormaArticoloVersione, NormaAtto, NotificaEmail, User, Verifica,
)  # fmt: skip
from common.monitoraggio import avvisi as av  # noqa: E402
from common.monitoraggio.modelli import AvvisoNormativo, NormaModifica, PreferenzaMonitoraggio  # noqa: E402
from common.normattiva import NormattivaError, parse_articolo  # noqa: E402
from common.testing import FakeNormattiva, html_articolo  # noqa: E402
from job import SyncJob  # noqa: E402
from repository import MySqlRepository  # noqa: E402

CODICE = "urn:nir:stato:decreto.legislativo:2023-03-31;36"
OGGI = date(2026, 12, 6)
SMTP = {"host": "smtp.example.it", "porta": 587, "sicurezza": "STARTTLS", "mittente": "AURA <aura@example.it>"}

VECCHIO_60 = {"1": "Nei documenti di gara è obbligatorio l'inserimento delle clausole di revisione prezzi.",
              "2": "Le clausole si attivano al verificarsi di variazioni superiori al 5 per cento."}  # fmt: skip
NUOVO_60 = {"1": "Nei documenti di gara è obbligatorio l'inserimento delle clausole di revisione prezzi.",
            "2": "Le clausole si attivano al verificarsi di variazioni superiori al 3 per cento."}  # fmt: skip
VECCHIO_50 = {"1": "Le stazioni appaltanti procedono all'affidamento diretto sotto 150.000 euro."}
NUOVO_50 = {"1": "Le stazioni appaltanti procedono all'affidamento diretto sotto 140.000 euro."}
TESTO_99 = {"1": "Disposizione invariata."}


class NormattivaProva(FakeNormattiva):
    """Il client finto con gli atti aggiornati nell'intervallo (o Normattiva non raggiungibile)."""

    def __init__(self, aggiornati: list[dict] | None = None, guasta: bool = False):
        super().__init__()
        self.aggiornati, self.guasta = aggiornati or [], guasta

    async def atti_aggiornati(self, da, a):
        if self.guasta:
            raise NormattivaError("Normattiva non raggiungibile: prova")
        return self.aggiornati


ATTO_36 = {"denominazioneAtto": "decreto legislativo", "annoProvvedimento": "2023", "meseProvvedimento": "3",
           "giornoProvvedimento": "31", "numeroProvvedimento": "36"}  # fmt: skip


def contratti_finti():
    async def leggi(richiesti: set[str]):
        leggi.richiesti = set(richiesti)
        return {
            "1": av.InfoContratto("26L01", "Manutenzione Ospedale", "rup@ausl.example.it", True,
                                  assistente_email="Assistente@ausl.example.it"),
            "2": av.InfoContratto("25L07", "Lavori conclusi", "rup@ausl.example.it", False),
            "3": av.InfoContratto("26S02", "Servizio pulizie", "esterno@ditta.example.it", True),
        }

    return leggi


class AvvisiSync(unittest.TestCase):
    def setUp(self):
        self.cartella = tempfile.TemporaryDirectory()
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.cartella.name}/s.db", poolclass=NullPool)
        self.sm = async_sessionmaker(self.motore, expire_on_commit=False)

        async def prepara():
            async with self.motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with self.sm() as db:
                ente = Ente(codice="ausl", nome="AUSL della Romagna", dati_json={}, moduli_json=[], smtp_json=SMTP)
                db.add(ente)
                await db.flush()
                self.ente_id = ente.id
                utenti = {}
                for nome, email in [("autore", "autore@ausl.example.it"), ("silenzioso", "zitto@ausl.example.it"),
                                    ("rup", "RUP@ausl.example.it"), ("assistente", "assistente@ausl.example.it")]:  # fmt: skip
                    u = User(ente_id=ente.id, username=nome, origine="LOCALE", email=email, ruoli=[])
                    db.add(u)
                    await db.flush()
                    utenti[nome] = u.id
                self.utenti = utenti
                db.add(PreferenzaMonitoraggio(user_id=utenti["silenzioso"], avvisi_normativi=False))
                db.add(NormaAtto(urn=CODICE, denominazione="decreto legislativo", data_provvedimento=date(2023, 3, 31),
                                 numero="36", citazione="D.Lgs. 31 marzo 2023, n. 36"))  # fmt: skip
                for art, commi in (("60", VECCHIO_60), ("50", VECCHIO_50), ("99", TESTO_99)):
                    a = parse_articolo(html_articolo(art, commi))
                    db.add(NormaArticoloVersione(urn_atto=CODICE, articolo=art, vigenza_inizio=date(2023, 7, 1),
                                                 struttura_json=a.to_dict(), testo_html=html_articolo(art, commi),
                                                 hash_testo=a.hash(), rinvii_json=[]))  # fmt: skip

                def bozza(oggetto, owner, contratto=None, riferimenti=()):
                    b = Bozza(ente_id=ente.id, owner_id=utenti[owner], modello_id="m", tipologia_atto="DET",
                              contratto_id=contratto, oggetto=oggetto,
                              riferimenti_json=[{"urn_atto": CODICE, "articolo": a} for a in riferimenti])  # fmt: skip
                    db.add(b)
                    return b

                bozza("Revisione prezzi lotto 1", "autore", "1", ["60"])
                libera = bozza("Affidamento diretto arredi", "autore")
                bozza("Atto di chi non vuole avvisi", "silenzioso", None, ["60"])
                bozza("Atto di un contratto chiuso", "autore", "2", ["60"])
                bozza("Atto con articolo invariato", "autore", None, ["99"])
                bozza("Pulizie: RUP esterno", "silenzioso", "3", ["50"])
                await db.flush()
                # riferimento trovato nel testo dall'ultima verifica (non dichiarato nella bozza)
                db.add(Verifica(ente_id=ente.id, bozza_id=libera.id, data_riferimento=OGGI, stato="COMPLETATA",
                                richiesta_da=utenti["autore"], esito_riferimenti={"riferimenti": [
                                    {"urn_atto": CODICE, "articolo": "50", "esito": "VIGENTE"}]}))  # fmt: skip
                await db.commit()

        asyncio.run(prepara())

    def tearDown(self):
        asyncio.run(self.motore.dispose())
        self.cartella.cleanup()

    def _giro(self, client, contratti=None):
        async def avvisi():
            async with self.sm() as s:
                return await av.avvisa_modifiche(s, contratti)

        job = SyncJob(MySqlRepository(self.motore), client, oggi=OGGI, ora=datetime(2026, 12, 6, 3, 30), avvisi=avvisi)
        return asyncio.run(job.esegui())

    def _tutti(self, modello):
        async def leggi():
            async with self.sm() as s:
                return list(await s.scalars(select(modello)))

        return asyncio.run(leggi())

    def _client_cambiato(self):
        client = NormattivaProva([ATTO_36])
        client.aggiungi(f"{CODICE}~art60", html_articolo("60", NUOVO_60), inizio=date(2026, 12, 1))
        client.aggiungi(f"{CODICE}~art50", html_articolo("50", NUOVO_50), inizio=date(2026, 11, 20))
        client.aggiungi(f"{CODICE}~art99", html_articolo("99", TESTO_99), inizio=date(2023, 7, 1))
        return client

    def test_articoli_cambiati_avvisi_raggruppati(self):
        lettore = contratti_finti()
        esito = self._giro(self._client_cambiato(), lettore)
        self.assertEqual((esito.stato, esito.articoli_controllati, esito.articoli_aggiornati), ("OK", 3, 2))
        self.assertEqual(lettore.richiesti, {"1", "2", "3"})

        modifiche = {m.articolo: m for m in self._tutti(NormaModifica)}
        self.assertEqual(set(modifiche), {"50", "60"})  # l'art. 99 non è cambiato
        m60 = modifiche["60"]
        self.assertEqual((m60.vigenza_inizio, m60.vigenza_precedente), (date(2026, 12, 1), date(2023, 7, 1)))
        self.assertIn("5 per cento", m60.testo_prima)
        self.assertIn("3 per cento", m60.testo_dopo)
        self.assertTrue(all(m.avvisata_il for m in modifiche.values()))

        avvisi = self._tutti(AvvisoNormativo)
        per_utente = {a.user_id: a for a in avvisi if a.user_id}
        # un avviso per persona: l'autore (due articoli, tre atti), il RUP utente di AURA, l'assistente al RUP
        # (19/12/2026), il RUP esterno
        self.assertEqual(set(per_utente), {self.utenti["autore"], self.utenti["rup"], self.utenti["assistente"]})
        self.assertEqual(len(avvisi), 4)
        autore = per_utente[self.utenti["autore"]]
        self.assertEqual(autore.oggetto, "[AURA] 2 norme cambiate citate nei tuoi atti")
        self.assertIn("art. 60, del D.Lgs. 31 marzo 2023, n. 36", autore.testo)
        self.assertIn("Nuovo testo in vigore dal 01/12/2026", autore.testo)
        self.assertIn("Nuovo testo in vigore dal 20/11/2026", autore.testo)
        self.assertIn("«Revisione prezzi lotto 1» (contratto 26L01 – Manutenzione Ospedale; tu sei: autore)", autore.testo)
        self.assertIn("«Affidamento diretto arredi» (atto libero; tu sei: autore)", autore.testo)  # dalla verifica
        self.assertNotIn("contratto chiuso", autore.testo)
        self.assertNotIn("articolo invariato", autore.testo)
        self.assertIn("- 2. Le clausole si attivano al verificarsi di variazioni superiori al 5 per cento.", autore.testo)
        self.assertIn("+ 2. Le clausole si attivano al verificarsi di variazioni superiori al 3 per cento.", autore.testo)
        self.assertIn("https://www.normattiva.it/uri-res/N2Ls?" + CODICE + "~art60", autore.testo)
        self.assertEqual([a["articolo"] for a in autore.dati_json["articoli"]], ["50", "60"])

        rup = per_utente[self.utenti["rup"]]
        self.assertEqual(rup.oggetto, "[AURA] Norma cambiata: art. 60, del D.Lgs. 31 marzo 2023, n. 36")
        self.assertIn("tu sei: RUP del contratto", rup.testo)
        assistente = per_utente[self.utenti["assistente"]]
        self.assertIn("«Revisione prezzi lotto 1» (contratto 26L01 – Manutenzione Ospedale; tu sei: assistente al RUP del contratto)",
                      assistente.testo)
        self.assertNotIn("Pulizie", assistente.testo)
        esterno = next(a for a in avvisi if a.user_id is None)
        self.assertEqual(esterno.email, "esterno@ditta.example.it")
        self.assertIn("«Pulizie: RUP esterno»", esterno.testo)

        email = sorted(n.destinatario for n in self._tutti(NotificaEmail))
        self.assertEqual(email, ["RUP@ausl.example.it", "assistente@ausl.example.it", "autore@ausl.example.it",
                                 "esterno@ditta.example.it"])
        self.assertTrue(all(n.origine == av.ORIGINE for n in self._tutti(NotificaEmail)))

        # giro successivo: niente di nuovo, nessun avviso in più
        self._giro(self._client_cambiato(), lettore)
        self.assertEqual(len(self._tutti(AvvisoNormativo)), 4)
        self.assertEqual(len(self._tutti(NormaModifica)), 2)

    def test_senza_nocobase_solo_autori(self):
        """Senza i contratti di NocoBase: avvisi agli autori, anche per gli atti di contratti chiusi."""
        self._giro(self._client_cambiato(), None)
        avvisi = self._tutti(AvvisoNormativo)
        self.assertEqual([a.user_id for a in avvisi], [self.utenti["autore"]])
        self.assertIn("contratto chiuso", avvisi[0].testo)

    def test_normattiva_non_raggiungibile(self):
        """Interrogazione fallita: nessuna modifica, nessun avviso, esito ERRORE registrato."""
        with self.assertRaises(NormattivaError):
            self._giro(NormattivaProva(guasta=True), contratti_finti())
        self.assertEqual(self._tutti(NormaModifica), [])
        self.assertEqual(self._tutti(AvvisoNormativo), [])

    def test_avvisi_non_riusciti_riprovati(self):
        """Un errore negli avvisi non annulla l'aggiornamento; le modifiche restano da avvisare."""

        async def guasto():
            raise RuntimeError("database occupato")

        job = SyncJob(MySqlRepository(self.motore), self._client_cambiato(), oggi=OGGI,
                      ora=datetime(2026, 12, 6, 3, 30), avvisi=guasto)  # fmt: skip
        self.assertEqual(asyncio.run(job.esegui()).stato, "OK")
        self.assertTrue(all(m.avvisata_il is None for m in self._tutti(NormaModifica)))

        async def riprova():
            async with self.sm() as s:
                return await av.avvisa_modifiche(s, None)

        self.assertEqual(asyncio.run(riprova())["modifiche"], 2)
        self.assertTrue(all(m.avvisata_il for m in self._tutti(NormaModifica)))


if __name__ == "__main__":
    unittest.main()
