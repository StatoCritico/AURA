"""Archivi → Webhook, Bitrix24 (common/webhook): client con limite di velocità senza attese vere,
batch, prova di connessione, anteprima e applicazione dei RUP con le regole delle copie notturne
(dominio, RUP attivo, utente unico e attivo, contratti chiusi saltati, solo i campi diversi),
errore su un elemento che non ferma gli altri, controllo delle uscite, mascheramento dell'indirizzo.
    python -m unittest common.tests.test_webhook_bitrix
"""

from __future__ import annotations

import asyncio
import unittest
from datetime import date

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from common.dati_ente import prova
from common.dati_ente.modelli import Contratto, Rup
from common.tests.bitrix24_finto import URL, Bitrix24Finto
from common.webhook import modelli as M
from common.webhook import rup as R
from common.webhook.bitrix24 import ClientBitrix24, ErroreBitrix, prova as prova_bitrix, query

PAOLO = {"ID": "11", "EMAIL": "Paolo.Bianco@ausl.example.it", "ACTIVE": True, "NAME": "Paolo", "LAST_NAME": "Bianco"}
LUCA = {"ID": "12", "EMAIL": "luca.verdi@ausl.example.it", "ACTIVE": True, "NAME": "Luca", "LAST_NAME": "Verdi"}


class Orologio:
    """Tempo finto: l'attesa fa avanzare l'orologio, nessuna attesa vera."""

    def __init__(self):
        self.t = 0.0
        self.attese: list[float] = []

    def __call__(self) -> float:
        return self.t

    async def attendi(self, s: float) -> None:
        self.attese.append(s)
        self.t += s


def client(finto: Bitrix24Finto, orologio: Orologio | None = None) -> ClientBitrix24:
    o = orologio or Orologio()
    return ClientBitrix24(URL, http=finto.client(), orologio=o, attesa=o.attendi)


def contratto(i, email, bitrix_id=None, attivo=True, codice=None):
    return R.ContrattoRup(id=i, codice=codice or f"C{i}", rup_email=email, bitrix_id=bitrix_id, rup_attivo=attivo)


class Decisione:
    def __init__(self, consentita, motivo=None):
        self.consentita, self.motivo = consentita, motivo


# dominio delle e-mail dei RUP dell'ente di prova (nella mappatura salvata del webhook)
DOMINIO = {"dominio": "ausl.example.it"}


class Bitrix24Test(unittest.TestCase):
    def test_indirizzo_mascherato_e_solo_https(self):
        self.assertIsNone(M.problema_url(URL))
        self.assertIn("https", M.problema_url("http://portale.example.it/rest/7/codicesegreto123/"))
        self.assertIsNotNone(M.problema_url("https://portale.example.it/api/7/codice/"))
        mascherato = M.maschera_url(URL)
        self.assertNotIn("codicesegreto123", mascherato)
        self.assertEqual(mascherato, "https://portale.example.it/rest/7/••••••/")
        self.assertEqual(M.portale(mascherato), "portale.example.it")

    def test_mappatura_predefinita_delle_copie_notturne(self):
        m = M.mappatura(None)
        self.assertEqual(m["dominio"], "")  # nessun dominio predefinito: lo imposta ogni ente
        self.assertEqual(m["entity_type_id"], 1044)
        self.assertEqual(M.campi_attivi(m), ["ufCrm13Rup", "assignedById"])
        self.assertTrue(M.mappatura_completa(m))
        self.assertIsNotNone(M.problema_mappatura({"campi_rup": {"ufCrm13Rup": False, "assignedById": False}}))
        self.assertEqual(M.campi_attivi({"campi_rup": {"ufCrm13Rup": True, "assignedById": False}}), ["ufCrm13Rup"])

    def test_query_come_php(self):
        q = query({"entityTypeId": 1044, "id": 5, "fields": {"ufCrm13Rup": [11], "assignedById": 11}})
        self.assertEqual(q, "entityTypeId=1044&id=5&fields%5BufCrm13Rup%5D%5B0%5D=11&fields%5BassignedById%5D=11")

    def test_limite_di_velocita_senza_attese_vere(self):
        finto = Bitrix24Finto()
        o = Orologio()

        async def prova_():
            async with client(finto, o) as c:
                for _ in range(4):
                    await c.risultato("profile")
                return c

        c = asyncio.run(prova_())
        self.assertEqual(c.chiamate, 4)
        self.assertEqual(o.attese, [0.5, 0.5, 0.5])  # 2 richieste al secondo
        # QUERY_LIMIT_EXCEEDED: si aspetta e si riprova
        finto.limite_una_volta = True
        o2 = Orologio()
        asyncio.run(client(finto, o2).risultato("profile"))
        self.assertIn(2.0, o2.attese)

    def test_errori_senza_indirizzo(self):
        finto = Bitrix24Finto()

        async def sbagliato():
            c = ClientBitrix24("https://portale.example.it/rest/7/altrocodice999/", http=finto.client(),
                               attesa=Orologio().attendi)
            await c.risultato("profile")

        with self.assertRaises(ErroreBitrix) as e:
            asyncio.run(sbagliato())
        self.assertIn("Webhook non valido", str(e.exception))
        self.assertNotIn("altrocodice999", str(e.exception))

    def test_prova_di_connessione(self):
        finto = Bitrix24Finto(utenti=[PAOLO, LUCA], scope=("crm",))
        esito = asyncio.run(prova_bitrix(client(finto), "portale.example.it", 1044))
        self.assertEqual(esito["utente"], "Servizio AURA")
        self.assertEqual(esito["permessi"], ["crm"])
        self.assertTrue(any("«user»" in a for a in esito["avvisi"]))
        self.assertIn({"entity_type_id": 1044, "titolo": "Contratti"}, esito["entita"])
        self.assertEqual(esito["utenti_attivi"], 2)
        utente = [c["nome"] for c in esito["campi"] if c["tipo"] == "user"]
        self.assertEqual(utente, ["assignedById", "ufCrm13Rup"])
        # solo letture
        self.assertFalse(finto.metodi("crm.item.update"))

    def _scenario(self):
        disattivato = {"ID": "20", "EMAIL": "mario.rossi@ausl.example.it", "ACTIVE": False}
        doppio = [{"ID": "30", "EMAIL": "anna.neri@ausl.example.it", "ACTIVE": True},
                  {"ID": "31", "EMAIL": "anna.neri@ausl.example.it", "ACTIVE": True}]  # fmt: skip
        finto = Bitrix24Finto(utenti=[PAOLO, LUCA, disattivato, *doppio], elementi={
            101: {"id": 101, "title": "25L07", "ufCrm13Rup": 99, "assignedById": 99},  # da aggiornare
            102: {"id": 102, "title": "24S05", "ufCrm13Rup": 11, "assignedById": 11},  # allineato
            103: {"id": 103, "title": "26L19", "ufCrm13Rup": None, "assignedById": 12},  # un campo diverso
            104: {"id": 104, "title": "23I34", "ufCrm13Rup": 1, "assignedById": 1},  # errore in scrittura
        })
        contratti = [
            contratto(1, "paolo.bianco@ausl.example.it", 101),
            contratto(2, "paolo.bianco@ausl.example.it", 102),
            contratto(5, "luca.verdi@ausl.example.it", 103),
            contratto(4, "paolo.bianco@ausl.example.it", 104),
            contratto(6, "paolo.bianco@ausl.example.it", 999),  # elemento inesistente
            contratto(7, "mario.rossi@ausl.example.it", 105),  # utente disattivato
            contratto(8, "anna.neri@ausl.example.it", 106),  # due utenti attivi
            contratto(9, "paolo.bianco@ausl.example.it", None),  # senza bitrix_id
            contratto(10, "paolo@altrodominio.it", 107),  # dominio diverso
            contratto(11, "ex.rup@ausl.example.it", 108, attivo=False),  # RUP non attivo
        ]
        return finto, contratti

    def test_anteprima_e_applica(self):
        finto, contratti = self._scenario()
        o = Orologio()
        a = asyncio.run(R.esegui(client(finto, o), DOMINIO, contratti, applica=False))
        c = a["conteggi"]
        self.assertEqual((c[R.DA_AGGIORNARE], c[R.ALLINEATO], c[R.NON_IN_BITRIX], c[R.AMBIGUO], c[R.SENZA_ID],
                          c[R.RUP_NON_VALIDO], c[R.ERRORE]), (3, 1, 1, 1, 1, 2, 1))  # fmt: skip
        self.assertFalse(finto.metodi("crm.item.update"))  # anteprima: sola lettura
        per = {r["contratto_id"]: r for r in a["righe"]}
        self.assertEqual(per[5]["campi"], ["ufCrm13Rup"])  # solo il campo diverso
        self.assertEqual(per[1]["utente_nome"], "Paolo Bianco")
        # una ricerca per e-mail diversa (cache per giro), tutte in un batch
        self.assertEqual(len(finto.metodi("user.get")), 4)
        self.assertNotIn("anna.neri", str(finto.metodi("crm.item.get")))

        finto.errori_update.add(104)
        p = asyncio.run(R.esegui(client(finto, o), DOMINIO, contratti, applica=True))
        c = p["conteggi"]
        self.assertEqual((c[R.AGGIORNATO], c[R.ERRORE]), (2, 2))  # l'errore su 104 non ferma gli altri
        self.assertEqual(finto.elementi[101]["ufCrm13Rup"], 11)
        self.assertEqual(finto.elementi[101]["assignedById"], 11)
        self.assertEqual(finto.elementi[103], {"id": 103, "title": "26L19", "ufCrm13Rup": 12, "assignedById": 12})
        self.assertEqual(finto.elementi[104]["ufCrm13Rup"], 1)
        self.assertTrue(any("Modifica non permessa" in e for e in p["errori"]))
        aggiornati = finto.metodi("crm.item.update")
        self.assertEqual(sorted(int(x["id"]) for x in aggiornati), [101, 103, 104])
        self.assertEqual(set(aggiornati[0]["fields"]), {"ufCrm13Rup", "assignedById"})
        # nessuna attesa vera, ma il limite è rispettato fra tutte le richieste
        self.assertTrue(all(x <= 0.5 for x in o.attese))
        # giro successivo: tutto allineato tranne l'errore
        q = asyncio.run(R.esegui(client(finto), DOMINIO, contratti, applica=False))
        self.assertEqual(q["conteggi"][R.DA_AGGIORNARE], 1)

    def test_campo_disattivato_e_multiplo(self):
        finto = Bitrix24Finto(utenti=[PAOLO], elementi={101: {"id": 101, "ufCrm13Rup": [], "assignedById": 5}})
        m = {"campi_rup": {"ufCrm13Rup": True, "assignedById": False}, "multipli": ["ufCrm13Rup"]}
        asyncio.run(R.esegui(client(finto), m, [contratto(1, "paolo.bianco@ausl.example.it", 101)], applica=True))
        self.assertEqual(finto.elementi[101], {"id": 101, "ufCrm13Rup": [11], "assignedById": 5})

    def test_controllo_delle_uscite(self):
        finto, contratti = self._scenario()
        visti = []

        async def nega_email(tipo, contenuto):
            visti.append((tipo, contenuto))
            return Decisione(tipo != "email", "Dati da confermare (email)")

        # manuale: errore chiaro, nessuna e-mail inviata
        with self.assertRaises(R.UscitaNonConsentita):
            asyncio.run(R.esegui(client(finto), DOMINIO, contratti, applica=False, controlla=nega_email))
        self.assertFalse(finto.metodi("user.get"))
        self.assertIn("paolo.bianco@ausl.example.it", visti[0][1])
        # automatico: le e-mail note si usano senza inviarle, le altre restano da confermare
        r = asyncio.run(R.esegui(client(finto), DOMINIO, contratti, applica=True, controlla=nega_email,
                                 utenti_noti={"paolo.bianco@ausl.example.it": 11}, usa_noti=True))
        self.assertFalse(finto.metodi("user.get"))
        self.assertEqual(r["conteggi"][R.DA_CONFERMARE], 3)  # luca, mario, anna
        self.assertEqual(finto.elementi[101]["ufCrm13Rup"], 11)
        self.assertEqual(visti[-1][0], "id")  # per gli elementi escono solo ID
        self.assertNotIn("@", str(visti[-1][1]))


class LetturaContrattiTest(unittest.TestCase):
    def test_contratti_validi_con_rup(self):
        async def prova_():
            motore = create_async_engine("sqlite+aiosqlite://")
            await prova.prepara(motore)
            async with AsyncSession(motore) as s:
                await s.execute(update(Contratto).where(Contratto.id == 1).values(bitrix_id=101))
                await s.execute(update(Contratto).where(Contratto.id == 4).values(valido_al=date(2026, 1, 1)))
                await s.execute(update(Rup).where(Rup.id == 2).values(attivo=False))
                await s.commit()
                tutti = await R.leggi_contratti(s)
                solo = await R.leggi_contratti(s, email=["LUCA.VERDI@ausl.example.it"])
                per_id = await R.leggi_contratti(s, contratti_id=[1])
            await motore.dispose()
            return tutti, solo, per_id

        tutti, solo, per_id = asyncio.run(prova_())
        self.assertEqual([c.id for c in tutti], [1, 2, 5])  # il 4 è chiuso, il 3 e il 6 senza RUP
        self.assertEqual(tutti[0].bitrix_id, 101)
        self.assertEqual([(c.id, c.rup_attivo) for c in solo], [(5, False)])
        self.assertEqual([c.id for c in per_id], [1])


if __name__ == "__main__":
    unittest.main()
