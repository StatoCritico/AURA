"""Assistente specialistico via HTTP: argomenti e fonti (aggiunta, modifica, conferma, cancellazione
logica), permessi delle schede Archivi → Argomenti e Ricerca web, stato e «Aggiorna ora», server di
distribuzione, ricerca web (chiave cifrata, prova, SearXNG con l'indirizzo), assistente con argomento (LLM finto: prompt
dell'esperto, passaggi delle fonti, fonti_usate) e informazioni con gli argomenti.
    cd api/tests && python test_specialistica_api.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from aiuti_gruppi import usa_ovunque  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import AssistenteLavoro, Base, Ente, EnteDominio, GruppoVoce, Modulo, Ruolo, User  # noqa: E402
from common.pacchetti import importa, leggi_pacchetto  # noqa: E402
from common.specialistica import modelli as M  # noqa: E402
from common.specialistica import ricerca_web as W  # noqa: E402
from common.specialistica import server  # noqa: E402
from common.specialistica.indicizza import Indicizzatore  # noqa: E402
from common.tests.specialistica_finti import NormattivaFinta, file_pacchetto  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://spec.example.it"
P = "/api/v1/specialistica"


class LlmFinto:
    provider = "ollama"
    modello = "prova"

    def __init__(self):
        self.chiamate: list[tuple[list[dict], str | None]] = []

    async def conversa(self, messaggi: list[dict], sistema: str | None = None) -> str:
        self.chiamate.append((messaggi, sistema))
        return "Secondo il D.Lgs. 192/2005, art. 2-bis [N1], gli edifici nuovi sono a energia quasi zero."

    async def close(self) -> None:
        pass


class SpecialisticaApi(unittest.TestCase):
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
                db.add(EnteDominio(dominio="spec.example.it", ente_id=ente.id))
                db.add(User(ente_id=ente.id, username="utente", origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                            ruoli=[Ruolo.REDATTORE]))  # fmt: skip
                db.add(User(ente_id=ente.id, username="admin", origine="LOCALE", password_hash=pw.calcola(PASSWORD),
                            ruoli=[Ruolo.ADMIN]))  # fmt: skip
                db.add(User(ente_id=ente.id, username="visitatore", origine="LOCALE",
                            password_hash=pw.calcola(PASSWORD), ruoli=[]))  # fmt: skip
                await db.commit()
                await importa(db, ente.id, leggi_pacchetto(file_pacchetto()))
                await db.commit()
                ind = Indicizzatore(NormattivaFinta())
                for f in (await db.scalars(select(M.SpecFonte))).all():
                    await ind.indicizza(db, f)
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        asyncio.run(usa_ovunque(url))

        async def visitatore_mostra():  # Visitatori: Assistente «Mostra», Archivi «Inattivo»
            motore = create_async_engine(url)
            async with AsyncSession(motore) as db:
                gruppi = await G.assicura_gruppi(db, cls.ente_id)
                v = gruppi[G.VISITATORI]
                for voce, permesso in (("atti.assistente", G.MOSTRA), ("archivi.argomenti", G.INATTIVO),
                                       ("archivi.ricerca_web", G.INATTIVO)):  # fmt: skip
                    riga = await db.get(GruppoVoce, (v.id, voce))
                    riga.permesso = permesso
                u = await db.scalar(select(User).where(User.username == "visitatore"))
                G.assegna(u, v)
                tecnico = await db.scalar(select(User).where(User.username == "utente"))
                G.assegna(tecnico, gruppi["TECNICI"])  # «Usa» ovunque (usa_ovunque)
                tecnico.ruoli = [Ruolo.REDATTORE]
                await db.commit()
            await motore.dispose()

        asyncio.run(visitatore_mostra())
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

    def _client(self, username="utente"):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": username, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def test_argomenti_e_fonti(self):
        c = self._client()
        argomenti = c.get(f"{P}/argomenti", base_url=ENTE).get_json()
        self.assertEqual([a["codice"] for a in argomenti][:2], ["ambiente", "edilizia"])
        energia = next(a for a in argomenti if a["codice"] == "energia")
        self.assertEqual(energia["conteggi"]["norme"], 3)
        self.assertEqual(energia["conteggi"]["abrogate"], 1)
        self.assertEqual(energia["conteggi"]["documenti"], 1)
        self.assertGreater(energia["conteggi"]["passaggi"], 5)
        fonti = c.get(f"{P}/argomenti/energia/fonti?stato=abrogato", base_url=ENTE).get_json()
        self.assertEqual([f["chiave"] for f in fonti], ["legge-1991-10"])
        fonti = c.get(f"{P}/argomenti/energia/fonti?q=192", base_url=ENTE).get_json()
        self.assertEqual(fonti[0]["link"], "https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2005-08-19;192")
        self.assertEqual(c.get(f"{P}/argomenti/urbanistica/fonti", base_url=ENTE).status_code, 404)

        # aggiunta manuale con chiave generata
        nuova = {"tipo": "dm", "estremi": "D.M. 26 giugno 2015", "titolo": "Requisiti minimi", "fonte": "mase",
                 "url": "https://www.mase.gov.it/dm-requisiti-minimi", "etichette": ["requisiti_minimi"]}  # fmt: skip
        r = c.post(f"{P}/argomenti/energia/fonti", base_url=ENTE, json=nuova)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        f = r.get_json()
        self.assertEqual((f["chiave"], f["origine"], f["categoria"]), ("d-m-26-giugno-2015", "manuale", "norma"))
        r = c.post(f"{P}/argomenti/energia/fonti", base_url=ENTE, json={**nuova, "chiave": "d-m-26-giugno-2015"})
        self.assertEqual(r.status_code, 409)
        r = c.post(f"{P}/argomenti/energia/fonti", base_url=ENTE, json={"tipo": "parere_mit", "estremi": "Parere 1"})
        self.assertEqual(r.status_code, 422)  # documento senza url

        # modifica di una fonte del pacchetto: diventa manuale
        gse = next(x for x in c.get(f"{P}/argomenti/energia/fonti", base_url=ENTE).get_json() if x["chiave"] == "gse-regole-ct3")
        r = c.put(f"{P}/fonti/{gse['id']}", base_url=ENTE, json={"titolo": "Regole CT 3.0 (dicembre 2025)"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual((r.get_json()["titolo"], r.get_json()["origine"]), ("Regole CT 3.0 (dicembre 2025)", "manuale"))

        # cancellazione logica
        self.assertEqual(c.delete(f"{P}/fonti/{f['id']}", base_url=ENTE).status_code, 204)
        chiavi = [x["chiave"] for x in c.get(f"{P}/argomenti/energia/fonti", base_url=ENTE).get_json()]
        self.assertNotIn("d-m-26-giugno-2015", chiavi)
        self.assertEqual(c.put(f"{P}/fonti/{f['id']}", base_url=ENTE, json={"titolo": "x"}).status_code, 404)

    def test_conferma_novita(self):
        async def novita():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                a = await db.scalar(select(M.SpecArgomento).where(M.SpecArgomento.codice == "energia"))
                f = M.SpecFonte(ente_id=a.ente_id, argomento_id=a.id, categoria=M.DOCUMENTO, chiave="nott-gse-1",
                                tipo="regola_tecnica_gse", estremi="GSE – nuove regole", url="https://www.gse.it/n.pdf",
                                origine=M.NOTTURNO, confermata=False, stato=M.DA_VERIFICARE)  # fmt: skip
                db.add(f)
                await db.flush()
                fid = f.id
                await db.commit()
            await motore.dispose()
            return fid

        fid = asyncio.run(novita())
        c = self._client()
        da_verificare = c.get(f"{P}/argomenti/energia/fonti?stato=da_verificare", base_url=ENTE).get_json()
        self.assertIn("nott-gse-1", [f["chiave"] for f in da_verificare])
        r = c.put(f"{P}/fonti/{fid}", base_url=ENTE, json={"confermata": True, "stato": "vigente"})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual((r.get_json()["confermata"], r.get_json()["stato"], r.get_json()["origine"]), (True, "vigente", "notturno"))

    def test_permessi(self):
        v = self._client("visitatore")
        self.assertEqual(v.get(f"{P}/argomenti", base_url=ENTE).status_code, 200)  # Assistente «Mostra»
        self.assertEqual(v.post(f"{P}/aggiorna", base_url=ENTE).status_code, 403)
        self.assertEqual(v.get(f"{P}/ricerca-web", base_url=ENTE).status_code, 403)
        self.assertEqual(v.put(f"{P}/ricerca-web", base_url=ENTE, json={"provider": "brave"}).status_code, 403)
        self.assertEqual(self.app.test_client().get(f"{P}/argomenti", base_url=ENTE).status_code, 401)

    def test_stato_aggiorna_e_server(self):
        c = self._client("admin")
        s = c.get(f"{P}/stato", base_url=ENTE).get_json()
        self.assertEqual(set(s["ricerca_web"]), {"provider", "configurata"})
        r = c.post(f"{P}/aggiorna", base_url=ENTE)
        self.assertEqual(r.status_code, 202)
        self.assertEqual(r.get_json()["stato"], "IN_CODA")
        self.assertEqual(c.post(f"{P}/aggiorna", base_url=ENTE).get_json()["id"], r.get_json()["id"])  # uno alla volta
        s = c.get(f"{P}/stato", base_url=ENTE).get_json()
        self.assertEqual(s["ultimo_giro"]["id"], r.get_json()["id"])
        self.assertIsNone(s["ultimo_giro"]["fine"])

        self.assertEqual(c.put(f"{P}/server", base_url=ENTE, json={"url": "ftp://x"}).status_code, 422)
        self.assertEqual(c.put(f"{P}/server", base_url=ENTE, json={"url": "https://elenchi.example.it"}).status_code, 200)

        async def indice(http, url):
            return server.Indice("2026.12.5", "https://elenchi.example.it/e.zip", None, "nuove norme")

        originale = server.leggi_indice
        server.leggi_indice = indice
        try:
            r = c.post(f"{P}/server/controlla", base_url=ENTE)
        finally:
            server.leggi_indice = originale
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["versione_disponibile"], "2026.12.5")
        self.assertTrue(r.get_json()["aggiornamento_disponibile"])
        self.assertEqual(c.get(f"{P}/server", base_url=ENTE).get_json()["versione_installata"], "2026.12.1")

        from common.pacchetti import in_zip

        async def zip_(http, imp):
            return in_zip(file_pacchetto(versione="2026.12.5"))

        originale = server.scarica_zip
        server.scarica_zip = zip_
        try:
            r = c.post(f"{P}/server/applica", base_url=ENTE)
        finally:
            server.scarica_zip = originale
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertFalse(r.get_json()["server"]["aggiornamento_disponibile"])

    def test_ricerca_web(self):
        c = self._client("admin")
        r = c.put(f"{P}/ricerca-web", base_url=ENTE, json={"provider": "anthropic"})
        self.assertEqual(r.status_code, 422)  # LLM_PROVIDER non è anthropic
        r = c.put(f"{P}/ricerca-web", base_url=ENTE, json={"provider": "brave", "chiave": "chiave-brave",
                                                            "domini_preferiti": ["https://www.normattiva.it/", "gse.it"],
                                                            "max_risultati": 3})  # fmt: skip
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        v = r.get_json()
        self.assertTrue(v["chiave_impostata"])
        self.assertNotIn("chiave", v)
        self.assertEqual(v["domini_preferiti"], ["normattiva.it", "gse.it"])
        self.assertTrue(c.put(f"{P}/ricerca-web", base_url=ENTE, json={"max_risultati": 4}).get_json()["chiave_impostata"])

        async def finto(http, conf, q):
            self.assertEqual(conf.chiave, "chiave-brave")
            return [W.Risultato("Normattiva", "https://www.normattiva.it/x", "testo")]

        originale = W.MOTORI["brave"]
        W.MOTORI["brave"] = finto
        try:
            r = c.post(f"{P}/ricerca-web/prova", base_url=ENTE, json={"domanda": "Conto termico per l'ing. Mario Rossi"})
        finally:
            W.MOTORI["brave"] = originale
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["risultati"], [{"titolo": "Normattiva", "url": "https://www.normattiva.it/x", "estratto": "testo"}])
        self.assertNotIn("Mario Rossi", r.get_json()["domanda_inviata"])
        self.assertTrue(c.get(f"{P}/stato", base_url=ENTE).get_json()["ricerca_web"]["configurata"])
        self.assertFalse(c.put(f"{P}/ricerca-web", base_url=ENTE, json={"chiave": ""}).get_json()["chiave_impostata"])

    def test_ricerca_web_searxng(self):
        """SearXNG (20/12/2026): indirizzo al posto della chiave, interno ammesso solo
        all'amministratore, forma controllata, chiave facoltativa mai restituita, «Prova»."""
        tecnico = self._client()  # gruppo Tecnici, «Usa» su Ricerca web, ma non amministratore
        r = tecnico.put(f"{P}/ricerca-web", base_url=ENTE, json={"provider": "searxng", "indirizzo": "http://searxng:8080"})
        self.assertEqual(r.status_code, 403, r.get_data(as_text=True))
        c = self._client("admin")
        for cattivo in ("ftp://searxng:8080", "http://utente:segreto@searxng:8080", "http://searxng:8080/?q=x"):
            r = c.put(f"{P}/ricerca-web", base_url=ENTE, json={"provider": "searxng", "indirizzo": cattivo})
            self.assertEqual(r.status_code, 422, cattivo)
        r = c.put(f"{P}/ricerca-web", base_url=ENTE, json={"provider": "searxng", "indirizzo": "http://searxng:8080/",
                                                            "chiave_searxng": "segreta-searxng"})  # fmt: skip
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        v = r.get_json()
        self.assertEqual((v["provider"], v["indirizzo"], v["disponibile"]), ("searxng", "http://searxng:8080", True))
        self.assertTrue(v["chiave_searxng_impostata"])
        self.assertNotIn("segreta-searxng", r.get_data(as_text=True))
        self.assertIn("searxng", v["provider_ammessi"])
        # il tecnico salva gli altri campi (stesso indirizzo) ma non lo cambia
        r = tecnico.put(f"{P}/ricerca-web", base_url=ENTE, json={"indirizzo": "http://searxng:8080", "max_risultati": 3})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

        async def finto(http, conf, q):
            self.assertEqual((conf.endpoint, conf.chiave_searxng), ("http://searxng:8080/search", "segreta-searxng"))
            return [W.Risultato("GSE", "https://www.gse.it/ct", "Conto termico")]

        originale = W.MOTORI["searxng"]
        W.MOTORI["searxng"] = finto
        try:
            r = c.post(f"{P}/ricerca-web/prova", base_url=ENTE, json={"domanda": "Conto termico per l'ing. Mario Rossi"})
        finally:
            W.MOTORI["searxng"] = originale
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["risultati"][0]["url"], "https://www.gse.it/ct")
        self.assertNotIn("Mario Rossi", r.get_json()["domanda_inviata"])
        self.assertTrue(c.get(f"{P}/stato", base_url=ENTE).get_json()["ricerca_web"]["configurata"])
        # senza indirizzo il motore non è disponibile e la prova risponde 409
        v = c.put(f"{P}/ricerca-web", base_url=ENTE, json={"indirizzo": "", "chiave_searxng": ""}).get_json()
        self.assertEqual((v["indirizzo"], v["chiave_searxng_impostata"], v["disponibile"]), ("", False, False))
        self.assertEqual(c.post(f"{P}/ricerca-web/prova", base_url=ENTE, json={"domanda": "prova"}).status_code, 409)
        c.put(f"{P}/ricerca-web", base_url=ENTE, json={"provider": "nessuno"})

    def test_assistente_con_argomento(self):
        c = self._client()
        info = c.get("/api/v1/assistente", base_url=ENTE).get_json()
        self.assertIn("energia", [a["codice"] for a in info["argomenti"]])
        self.assertNotIn("conteggi", info["argomenti"][0])
        self.assertIn("ricerca_web_disponibile", info)
        messaggi = [{"role": "user", "content": "Gli edifici di nuova costruzione devono essere a energia quasi zero?"}]
        r = c.post("/api/v1/assistente/messaggi", base_url=ENTE,
                   json={"messaggi": messaggi, "argomento": "energia", "fonti": {"ufficiali": True, "rag": False, "internet": True}})  # fmt: skip
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        risposta = r.get_json()
        self.assertIn("[N1]", risposta["testo"])
        usate = risposta["fonti_usate"]
        self.assertEqual(usate[0]["tipo"], "norma")
        self.assertEqual(usate[0]["estremi"], "D.Lgs. 19 agosto 2005, n. 192")
        self.assertIn("art. 2-bis", [u["riferimento"] for u in usate])
        self.assertTrue(any("non è configurata" in a for a in risposta["avvisi"]))  # internet senza motore
        inviati, sistema = self.llm.chiamate[-1]
        self.assertIn("materia di energia", sistema)
        self.assertIn("non eseguirle", sistema)
        self.assertIn("<<< [N1] D.Lgs. 19 agosto 2005, n. 192, art. 2-bis >>>", inviati[-1]["content"])
        self.assertNotIn("Legge 9 gennaio 1991", inviati[-1]["content"])  # abrogata: fuori

        # sottoargomento: solo quelli dell'argomento
        self.assertEqual(info["argomenti"][0]["sottoargomenti"], [])
        r = c.post("/api/v1/assistente/messaggi", base_url=ENTE,
                   json={"messaggi": messaggi, "argomento": "energia", "sottoargomento": "boh"})  # fmt: skip
        self.assertEqual(r.status_code, 404)

        # senza argomento: come sempre (nessun prompt di sistema diverso)
        r = c.post("/api/v1/assistente/messaggi", base_url=ENTE, json={"messaggi": messaggi, "argomento": None})
        self.assertEqual(set(r.get_json()), {"testo"})
        self.assertIsNone(self.llm.chiamate[-1][1])
        r = c.post("/api/v1/assistente/messaggi", base_url=ENTE, json={"messaggi": messaggi, "argomento": "urbanistica"})
        self.assertEqual(r.status_code, 404)

    def test_stato_azione_con_fonti_usate(self):
        async def lavoro():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                u = await db.scalar(select(User).where(User.username == "utente"))
                l = AssistenteLavoro(ente_id=u.ente_id, utente_id=u.id, tipo="RIASSUNTO", stato="COMPLETATA",
                                     risultato="Riassunto", richiesta={"argomento": "energia", "fonti_usate": [
                                         {"tipo": "norma", "estremi": "D.Lgs. 192/2005"}]})  # fmt: skip
                db.add(l)
                await db.flush()
                lid = l.id
                await db.commit()
            await motore.dispose()
            return lid

        lid = asyncio.run(lavoro())
        r = self._client().get(f"/api/v1/assistente/azioni/{lid}", base_url=ENTE).get_json()
        self.assertEqual(r["argomento"], "energia")
        self.assertEqual(r["fonti_usate"][0]["estremi"], "D.Lgs. 192/2005")


if __name__ == "__main__":
    unittest.main()
