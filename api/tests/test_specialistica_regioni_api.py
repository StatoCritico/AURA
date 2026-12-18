"""Assistente specialistico, normativa regionale via HTTP: GET /specialistica/regioni, regione
dell'ente (GET/PUT /specialistica/impostazioni), conteggi `regionali` e `bandi_aperti` per regione,
filtri `ambito` e `regione` delle fonti, fonti regionali e bandi aggiunti e modificati a mano,
informazioni dell'assistente con le regioni, messaggi con `regione` (null = quella dell'ente; regione
senza elenchi dichiarata; regione sconosciuta) e `fonti_usate` con ambito, regione e scadenza, azioni
con la regione. Dati finti, LLM finto.
    cd api/tests && python test_specialistica_regioni_api.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from aiuti_gruppi import usa_ovunque  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, Modulo, Ruolo, User  # noqa: E402
from common.pacchetti import importa, leggi_pacchetto  # noqa: E402
from common.specialistica import modelli as M  # noqa: E402
from common.specialistica.indicizza import Indicizzatore  # noqa: E402
from common.tests.specialistica_finti import NormattivaFinta, file_pacchetto_regioni  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://regioni.example.it"
P = "/api/v1/specialistica"


class LlmFinto:
    provider = "ollama"
    modello = "prova"

    def __init__(self):
        self.chiamate: list[tuple[list[dict], str | None]] = []
        self.risposta = "Risposta finta [N1]."

    async def conversa(self, messaggi: list[dict], sistema: str | None = None) -> str:
        self.chiamate.append((messaggi, sistema))
        return self.risposta

    async def close(self) -> None:
        pass


class RegioniApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with AsyncSession(motore, expire_on_commit=False) as db:
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[Modulo.ASSISTENTE])
                db.add(ente)
                await db.flush()
                cls.ente_id = ente.id
                db.add(EnteDominio(dominio="regioni.example.it", ente_id=ente.id))
                db.add(User(ente_id=ente.id, username="admin", origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                            ruoli=[Ruolo.ADMIN]))  # fmt: skip
                await db.commit()
                await importa(db, ente.id, leggi_pacchetto(file_pacchetto_regioni()))
                await db.commit()
                ind = Indicizzatore(NormattivaFinta())
                for f in (await db.scalars(select(M.SpecFonte))).all():
                    await ind.indicizza(db, f)
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        asyncio.run(usa_ovunque(url))
        settings = Settings(_env_file=None, secondo_fattore_amministratori=False,  # AURA S1
                            database_url=url, jwt_secret="x" * 40, cookie_secure=False,
                            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name,
                            chiave_cifratura="segreto-di-prova")  # fmt: skip
        cls.app = create_app(settings)
        cls.url = url

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    def setUp(self):
        self.llm = LlmFinto()
        self.app.state.llm = self.llm
        self.c = self.app.test_client()
        r = self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "admin", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def test_regioni_e_impostazioni(self):
        regioni = self.c.get(f"{P}/regioni", base_url=ENTE).get_json()
        self.assertEqual([(r["codice"], r["elenchi"]) for r in regioni], [("emilia_romagna", True), ("lombardia", False)])
        self.assertEqual(regioni[0]["fonti"], [{"nome": "Bollettino finto", "url": "https://bur.regione-finta.example.it/"}])
        self.assertEqual(self.c.get(f"{P}/impostazioni", base_url=ENTE).get_json(), {"regione": "emilia_romagna"})
        self.assertEqual(self.c.put(f"{P}/impostazioni", base_url=ENTE, json={"regione": "atlantide"}).status_code, 422)
        r = self.c.put(f"{P}/impostazioni", base_url=ENTE, json={"regione": "lombardia"})
        self.assertEqual(r.get_json(), {"regione": "lombardia"})
        info = self.c.get("/api/v1/assistente", base_url=ENTE).get_json()
        self.assertEqual(info["regione_ente"], "lombardia")
        self.assertEqual(info["regioni"][0], {"codice": "emilia_romagna", "nome": "Emilia-Romagna", "elenchi": True})
        self.c.put(f"{P}/impostazioni", base_url=ENTE, json={"regione": "emilia_romagna"})

    def test_conteggi_e_filtri(self):
        energia = next(a for a in self.c.get(f"{P}/argomenti", base_url=ENTE).get_json() if a["codice"] == "energia")
        self.assertEqual(energia["conteggi"]["regionali"], 5)
        self.assertEqual(energia["conteggi"]["bandi_aperti"], 1)  # scaduto e per le imprese no
        lombardia = next(a for a in self.c.get(f"{P}/argomenti?regione=lombardia", base_url=ENTE).get_json()
                         if a["codice"] == "energia")  # fmt: skip
        self.assertEqual((lombardia["conteggi"]["regionali"], lombardia["conteggi"]["bandi_aperti"]), (0, 0))
        self.assertLess(lombardia["conteggi"]["passaggi"], energia["conteggi"]["passaggi"])
        regionali = self.c.get(f"{P}/argomenti/energia/fonti?regione=emilia_romagna", base_url=ENTE).get_json()
        self.assertEqual({f["ambito"] for f in regionali}, {"regionale"})
        bando = next(f for f in regionali if f["chiave"] == "bando-aperto")
        self.assertEqual((bando["scadenza"], bando["apertura"], bando["destinatari"], bando["stato_bando"], bando["programma"]),
                         ("2099-12-31", "2026-01-01", ["enti_pubblici", "imprese"], "aperto", "PR FESR finto"))  # fmt: skip
        nazionali = self.c.get(f"{P}/argomenti/energia/fonti?ambito=nazionale", base_url=ENTE).get_json()
        self.assertTrue(nazionali and all(f["regione"] is None for f in nazionali))
        # stessa chiave nell'elenco nazionale e in quello regionale
        tutte = self.c.get(f"{P}/argomenti/energia/fonti?q=dlgs-2005-192", base_url=ENTE).get_json()
        self.assertEqual(sorted(str(f["regione"]) for f in tutte), ["None", "emilia_romagna"])

    def test_fonti_regionali_e_bandi_a_mano(self):
        bando = {"tipo": "bando", "estremi": "Bando finto manuale", "url": "https://fesr.example.it/manuale",
                 "ambito": "regionale", "regione": "emilia_romagna", "scadenza": "2099-01-31",
                 "destinatari": ["enti_pubblici"], "stato_bando": "in_arrivo", "programma": "PR FESR finto"}  # fmt: skip
        r = self.c.post(f"{P}/argomenti/energia/fonti", base_url=ENTE, json=bando)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        f = r.get_json()
        self.assertEqual((f["ambito"], f["regione"], f["scadenza"], f["stato_bando"]),
                         ("regionale", "emilia_romagna", "2099-01-31", "in_arrivo"))  # fmt: skip
        r = self.c.post(f"{P}/argomenti/energia/fonti", base_url=ENTE, json={**bando, "regione": None})
        self.assertEqual(r.status_code, 422)  # regionale senza regione
        r = self.c.post(f"{P}/argomenti/energia/fonti", base_url=ENTE, json={**bando, "regione": "atlantide"})
        self.assertEqual(r.status_code, 422)
        r = self.c.post(f"{P}/argomenti/energia/fonti", base_url=ENTE, json={**bando, "scadenza": "31/01/2099"})
        self.assertEqual(r.status_code, 422)
        # stessa chiave in un altro elenco: ammessa; nello stesso: conflitto
        lr = {"tipo": "legge_regionale", "estremi": "L.R. finta manuale", "chiave": "dlgs-2005-192",
              "url": "https://demetra.example.it/finta", "fonte": "demetra", "ambito": "regionale", "regione": "lombardia"}  # fmt: skip
        r = self.c.post(f"{P}/argomenti/energia/fonti", base_url=ENTE, json=lr)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(self.c.post(f"{P}/argomenti/energia/fonti", base_url=ENTE, json=lr).status_code, 409)
        # una fonte a mano non rende vero «elenchi» delle regioni (vale per gli elenchi importati)
        self.assertTrue(next(x for x in self.c.get(f"{P}/regioni", base_url=ENTE).get_json() if x["codice"] == "lombardia")
                        ["elenchi"] is False)
        self.assertEqual(self.c.delete(f"{P}/fonti/{r.get_json()['id']}", base_url=ENTE).status_code, 204)
        # modifica: il bando chiude, poi diventa una prassi nazionale (i campi del bando si tolgono)
        r = self.c.put(f"{P}/fonti/{f['id']}", base_url=ENTE, json={"stato_bando": "chiuso"})
        self.assertEqual(r.get_json()["stato_bando"], "chiuso")
        r = self.c.put(f"{P}/fonti/{f['id']}", base_url=ENTE, json={"tipo": "prassi", "ambito": "nazionale", "regione": None})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual((r.get_json()["ambito"], r.get_json()["regione"], r.get_json()["scadenza"]), ("nazionale", None, None))

    def test_messaggi_con_regione(self):
        messaggi = [{"role": "user", "content": "Ci sono contributi per il teleriscaldamento?"}]
        corpo = {"messaggi": messaggi, "argomento": "energia", "fonti": {"ufficiali": True}, "regione": None}
        r = self.c.post("/api/v1/assistente/messaggi", base_url=ENTE, json=corpo)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        risposta = r.get_json()
        self.assertEqual(risposta["regione"], "emilia_romagna")  # null: quella dell'ente
        bando = next(f for f in risposta["fonti_usate"] if f["estremi"] == "Bando finto aperto sul teleriscaldamento")
        self.assertEqual((bando["tipo"], bando["ambito"], bando["regione"], bando["scadenza"]),
                         ("documento", "regionale", "emilia_romagna", "2099-12-31"))  # fmt: skip
        self.assertFalse(any("scaduto" in f["estremi"] or "imprese" in f["estremi"] for f in risposta["fonti_usate"]))
        inviati, sistema = self.llm.chiamate[-1]
        self.assertIn("regione Emilia-Romagna", sistema)
        self.assertIn("norma regionale – Emilia-Romagna", inviati[-1]["content"])

        r = self.c.post("/api/v1/assistente/messaggi", base_url=ENTE, json={**corpo, "regione": "lombardia"})
        risposta = r.get_json()
        self.assertEqual(risposta["regione"], "lombardia")
        self.assertTrue(any("Lombardia" in a for a in risposta["avvisi"]))  # senza elenchi: dichiarato
        self.assertIn("non sono ancora disponibili le fonti della regione Lombardia", self.llm.chiamate[-1][1])
        self.assertTrue(all(f["regione"] is None for f in risposta["fonti_usate"]))
        r = self.c.post("/api/v1/assistente/messaggi", base_url=ENTE, json={**corpo, "regione": "atlantide"})
        self.assertEqual(r.status_code, 422)
        # senza argomento la regione si ignora
        r = self.c.post("/api/v1/assistente/messaggi", base_url=ENTE,
                        json={"messaggi": messaggi, "argomento": None, "regione": "atlantide"})  # fmt: skip
        self.assertEqual(set(r.get_json()), {"testo"})

    def test_etichette_citate(self):
        """A1 (MikeOSS) nello specialistico: le etichette citate si confrontano con i passaggi ricevuti;
        una fonte citata che non c'era diventa un avviso."""
        self.llm.risposta = "Secondo la fonte [N1] sì; vedi anche [N1] e [N77]."
        corpo = {"messaggi": [{"role": "user", "content": "Ci sono contributi per il teleriscaldamento?"}],
                 "argomento": "energia", "fonti": {"ufficiali": True}}  # fmt: skip
        r = self.c.post("/api/v1/assistente/messaggi", base_url=ENTE, json=corpo)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        risposta = r.get_json()
        esiti = {e["etichetta"]: e["esito"] for e in risposta["etichette"]}
        self.assertEqual(esiti, {"N1": "presente", "N77": "inesistente"})
        self.assertTrue(next(e for e in risposta["etichette"] if e["etichetta"] == "N1")["fonte"])
        self.assertTrue(any("[N77]" in a and "non è tra le fonti" in a for a in risposta["avvisi"]))
        # pulsanti nell'app: una voce per ogni etichetta scritta, nell'ordine del testo
        self.assertEqual([(c["marcatore"], c["esito"], c["indice"]) for c in risposta["citazioni"]],
                         [("[N1]", "fonte_presente", 0), ("[N1]", "fonte_presente", 1), ("[N77]", "fonte_inesistente", 2)])
        self.assertTrue(risposta["citazioni"][0]["dopo"])  # inizio del passaggio ricevuto
        self.assertFalse(any("nessun passaggio delle fonti ufficiali" in a for a in risposta["avvisi"]))
        self.assertNotIn("---", risposta["testo"])  # A7: nessun falso allarme sulle fonti ufficiali

    def test_senza_fonti_ufficiali_trovate(self):
        """Nessun passaggio [N…]/[D…] per la domanda: avviso che le norme citate non sono verificate."""
        from common.specialistica import contesto

        self.llm.risposta = "Vale il D.Lgs. 192/2005."
        corpo = {"messaggi": [{"role": "user", "content": "Domanda senza fonti"}], "argomento": "energia",
                 "fonti": {"ufficiali": True}}  # fmt: skip
        originale = contesto.costruisci

        async def senza_passaggi(*a, **k):
            c = await originale(*a, **k)
            c.blocchi = [b for b in c.blocchi if not b.startswith(("<<< [N", "<<< [D"))]
            return c

        with mock.patch.object(contesto, "costruisci", senza_passaggi):
            r = self.c.post("/api/v1/assistente/messaggi", base_url=ENTE, json=corpo)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertTrue(any("nessun passaggio delle fonti ufficiali" in a for a in r.get_json()["avvisi"]))

    def test_messaggi_via_server_mcp(self):
        """Fonti ufficiali dal server MCP «specialistica» (l'applicazione di mcp-specialistica in memoria);
        stessa risposta del recupero interno; server muto: recupero interno con l'avviso."""
        import httpx
        from sqlalchemy.pool import NullPool

        sys.path.append(str(RADICE / "mcp-specialistica" / "src"))
        import servizio as SV

        from common.archivi.modelli import ServerMcp
        from common.specialistica import sorgente

        async def server(attivo: bool | None):
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                s = await db.scalar(select(ServerMcp).where(ServerMcp.codice == "specialistica"))
                if attivo is None:
                    if s is not None:
                        await db.delete(s)
                elif s is None:
                    db.add(ServerMcp(codice="specialistica", nome="Assistente specialistico", predefinito=True,
                                     url="http://mcp-specialistica:8000/mcp", attivo=attivo, esterno=False))  # fmt: skip
                else:
                    s.attivo = attivo
                await db.commit()
            await motore.dispose()

        from sqlalchemy.ext.asyncio import async_sessionmaker

        motore_mcp = create_async_engine(self.url, poolclass=NullPool)
        app_mcp = SV.App(SV.Servizio(async_sessionmaker(motore_mcp, expire_on_commit=False), ente="ausl"))
        chiamate: list[str] = []

        class Registro(httpx.ASGITransport):
            async def handle_async_request(self, request):
                if b"tools/call" in request.content:
                    chiamate.append(request.content.decode())
                return await super().handle_async_request(request)

        corpo = {"messaggi": [{"role": "user", "content": "Ci sono contributi per il teleriscaldamento?"}],
                 "argomento": "energia", "fonti": {"ufficiali": True}, "regione": "emilia_romagna"}  # fmt: skip
        try:
            asyncio.run(server(True))
            sorgente._HTTP = httpx.AsyncClient(transport=Registro(app=app_mcp))
            via_mcp = self.c.post("/api/v1/assistente/messaggi", base_url=ENTE, json=corpo).get_json()
            self.assertEqual(len(chiamate), 2)  # cerca_fonti e bandi_aperti («contributi»)
            self.assertFalse(any("Server MCP" in a for a in via_mcp["avvisi"]), via_mcp["avvisi"])
            asyncio.run(server(False))
            interno = self.c.post("/api/v1/assistente/messaggi", base_url=ENTE, json=corpo).get_json()
            self.assertEqual(len(chiamate), 2)
            self.assertEqual(via_mcp["fonti_usate"], interno["fonti_usate"])
            self.assertTrue(via_mcp["fonti_usate"])
            self.assertTrue(any("disattivato" in a for a in interno["avvisi"]))
            asyncio.run(server(True))

            def muto(request):
                raise httpx.ConnectError("rifiutata", request=request)

            sorgente._HTTP = httpx.AsyncClient(transport=httpx.MockTransport(muto))
            r = self.c.post("/api/v1/assistente/messaggi", base_url=ENTE, json=corpo)
            self.assertEqual(r.status_code, 200)
            self.assertTrue(any("non risponde" in a for a in r.get_json()["avvisi"]))
            self.assertEqual(r.get_json()["fonti_usate"], interno["fonti_usate"])
        finally:
            sorgente._HTTP = None
            asyncio.run(server(None))
            asyncio.run(motore_mcp.dispose())


if __name__ == "__main__":
    unittest.main()
