"""«Mostra» = sola consultazione in tutte le schede (decisione dell'utente dell'1/12/2026): con un
gruppo che ha «Mostra» su tutte le schede le letture rispondono, le modifiche, gli avvii e le
esportazioni o gli scaricamenti no (403 «Solo consultazione: permesso Mostra»); con «Usa» sì.
Almeno un endpoint per area: Patrimonio, Contratti, Atti (I miei atti, Libreria, Controllo,
Modelli, Assistente), Archivi, Trasparenza (Verifiche ANAC, Anticorruzione, Performance,
relazioni), Strumenti. Gli utenti hanno tutti i ruoli interni non amministrativi, così decide
solo il permesso del gruppo. Il ruolo ADMIN passa sempre.
    cd api/tests && python test_mostra_api.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.config import Settings  # noqa: E402
from common.models import Base, Ente, EnteDominio, Gruppo, GruppoVoce, Modulo, Ruolo, User  # noqa: E402
from common.nocobase import prova  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://mostra.example.it"
RUOLI = [r for r in Ruolo.TUTTI if r != Ruolo.ADMIN]
SOLO_CONSULTAZIONE = "Solo consultazione: permesso Mostra"

# letture: rispondono con «Mostra» (e con «Usa»)
LETTURE = [
    "/api/v1/patrimonio/sedi",
    "/api/v1/patrimonio/tabelle",
    "/api/v1/contratti/operatori",
    "/api/v1/contratti/contratti",
    "/api/v1/bozze",
    "/api/v1/riferimenti",
    "/api/v1/controllo/controlli",
    "/api/v1/configurazione",
    "/api/v1/archivi/fonti",
    "/api/v1/archivi/mef",
    "/api/v1/archivi/monitor",
    "/api/v1/archivi/popola",
    "/api/v1/trasparenza/schemi",
    "/api/v1/trasparenza/procedimenti",
    "/api/v1/anticorruzione/aree",
    "/api/v1/anticorruzione/catalogo",
    "/api/v1/anticorruzione/proposte",
    "/api/v1/performance/piao",
    "/api/v1/performance/proposte",
    "/api/v1/strumenti/conversioni",
    "/api/v1/ricerche/feedback",
]

# (metodo, percorso, corpo): modifiche, avvii, esportazioni e scaricamenti. Con «Mostra» 403;
# con «Usa» non 403 (il resto della richiesta può non essere valido: 404, 422...)
SCRITTURE = [
    # Patrimonio
    ("get", "/api/v1/patrimonio/sedi/esporta?formato=csv", None),
    ("post", "/api/v1/patrimonio/sedi", {}),
    ("post", "/api/v1/patrimonio/visure/scarica", {}),
    ("post", "/api/v1/patrimonio/visure/allinea/anteprima", {}),
    # Contratti
    ("get", "/api/v1/contratti/operatori/csv", None),
    ("post", "/api/v1/contratti/operatori", {}),
    ("post", "/api/v1/contratti/contratti", {}),
    # Atti: I miei atti, Libreria normativa, Controllo atti, Modelli e checklist, Assistente
    ("post", "/api/v1/bozze", {}),
    ("post", "/api/v1/bozze/espandi", {}),
    ("get", "/api/v1/bozze/inesistente/documento", None),
    ("post", "/api/v1/verifiche", {"bozza_id": "inesistente"}),
    ("post", "/api/v1/verifiche", {"atto_controllato_id": "inesistente"}),
    ("post", "/api/v1/norme", {}),
    ("post", "/api/v1/riferimenti", {}),
    ("delete", "/api/v1/riferimenti/inesistente", None),
    ("post", "/api/v1/norme-manuali", {}),
    ("post", "/api/v1/controllo/controlli", {}),
    ("get", "/api/v1/controllo/atti/inesistente/file", None),
    ("put", "/api/v1/configurazione/modello/inesistente/bozza", {}),
    ("post", "/api/v1/proposte", {}),
    ("post", "/api/v1/assistente/sessione", {}),
    ("post", "/api/v1/assistente/messaggi", {}),
    # Archivi
    ("post", "/api/v1/archivi/fonti", {}),
    ("post", "/api/v1/archivi/mef/scarica", {}),
    ("post", "/api/v1/archivi/monitor", {}),
    ("post", "/api/v1/archivi/popola/comuni/scarica", {}),
    # Trasparenza: Verifiche ANAC
    ("post", "/api/v1/trasparenza/esporta", {}),
    ("post", "/api/v1/trasparenza/analisi", {}),
    ("post", "/api/v1/trasparenza/procedimenti", {}),
    # Trasparenza: Anticorruzione
    ("post", "/api/v1/anticorruzione/aree", {}),
    ("post", "/api/v1/anticorruzione/proposte", {}),
    ("post", "/api/v1/anticorruzione/elenco/esporta", {}),
    ("get", "/api/v1/anticorruzione/esporta/ptpct", None),
    ("post", "/api/v1/anticorruzione/catalogo", {}),
    ("post", "/api/v1/relazioni/RPCT/testo", {}),
    ("post", "/api/v1/relazioni/esporta", {}),
    # Trasparenza: Performance
    ("post", "/api/v1/performance/piao", {}),
    ("post", "/api/v1/performance/proposte", {}),
    # Strumenti
    ("post", "/api/v1/strumenti/conversioni", {}),
    ("get", "/api/v1/strumenti/conversioni/inesistente/file", None),
    ("put", "/api/v1/ricerche/feedback/inesistente/gestione", {}),
    ("get", "/api/v1/ricerche/esporta/feedback", None),
]


class MostraApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from main import create_app

        cls.cartella = tempfile.TemporaryDirectory()
        url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"

        async def dati():
            motore = create_async_engine(url)
            async with motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            await prova.prepara(motore)
            async with AsyncSession(motore) as db:
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=list(Modulo.TUTTI))
                db.add(ente)
                await db.flush()
                db.add(EnteDominio(dominio="mostra.example.it", ente_id=ente.id))
                for codice, permesso in (("CONSULTA", G.MOSTRA), ("OPERA", G.USA)):
                    gruppo = Gruppo(ente_id=ente.id, codice=codice, nome=codice.title(), ordine=10, ruoli=RUOLI)
                    db.add(gruppo)
                    await db.flush()
                    db.add_all([GruppoVoce(gruppo_id=gruppo.id, voce=v, permesso=permesso) for v in G.FOGLIE])
                    db.add(User(ente_id=ente.id, username=codice.lower(), origine="LOCALE", gruppo_id=gruppo.id,
                                password_hash=pw.calcola(PASSWORD), ruoli=RUOLI))  # fmt: skip
                db.add(User(ente_id=ente.id, username="admin", origine="LOCALE",
                            password_hash=pw.calcola(PASSWORD), ruoli=[Ruolo.ADMIN]))  # fmt: skip
                await db.commit()
            await motore.dispose()

        asyncio.run(dati())
        settings = Settings(
            secondo_fattore_amministratori=False,  # AURA S1: accesso degli admin con la sola password
            _env_file=None, database_url=url, jwt_secret="x" * 40, cookie_secure=False, nocobase_ente="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=5,
            rabbitmq_url="amqp://nessuno:nessuno@127.0.0.1:1/",
        )  # fmt: skip
        cls.app = create_app(settings)

    @classmethod
    def tearDownClass(cls):
        cls.cartella.cleanup()

    def _client(self, username):
        c = self.app.test_client()
        r = c.post("/api/v1/auth/login", base_url=ENTE, json={"username": username, "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return c

    def _richiesta(self, c, metodo, percorso, corpo):
        return getattr(c, metodo)(percorso, base_url=ENTE, json=corpo) if corpo is not None else getattr(c, metodo)(
            percorso, base_url=ENTE)

    def test_letture_con_mostra(self):
        for username in ("consulta", "opera"):
            c = self._client(username)
            for percorso in LETTURE:
                with self.subTest(utente=username, percorso=percorso):
                    r = c.get(percorso, base_url=ENTE)
                    self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:300])

    def test_scritture_ed_esportazioni_con_mostra(self):
        c = self._client("consulta")
        for metodo, percorso, corpo in SCRITTURE:
            with self.subTest(metodo=metodo, percorso=percorso):
                r = self._richiesta(c, metodo, percorso, corpo)
                self.assertEqual(r.status_code, 403, r.get_data(as_text=True)[:300])
                self.assertEqual(r.get_json()["detail"], SOLO_CONSULTAZIONE)

    def test_scritture_ed_esportazioni_con_usa(self):
        for username in ("opera", "admin"):
            c = self._client(username)
            for metodo, percorso, corpo in SCRITTURE:
                with self.subTest(utente=username, metodo=metodo, percorso=percorso):
                    r = self._richiesta(c, metodo, percorso, corpo)
                    self.assertNotEqual(r.status_code, 403, r.get_data()[:300])
            # alcune vanno fino in fondo
            self.assertEqual(c.get("/api/v1/contratti/operatori/csv", base_url=ENTE).status_code, 200)
            self.assertEqual(c.get("/api/v1/patrimonio/sedi/esporta?formato=csv", base_url=ENTE).status_code, 200)
            self.assertEqual(c.get("/api/v1/anticorruzione/esporta/ptpct", base_url=ENTE).status_code, 200)

    def test_scheda_per_scheda(self):
        """Il permesso conta per la scheda della richiesta: «Usa» su Contratti → Operatori non
        basta per i Contratti, «Usa» su Archivi → Aggiornamenti non basta per il Censimento MEF."""

        from sqlalchemy import update

        async def imposta(voci: dict[str, str]):
            motore = create_async_engine(f"sqlite+aiosqlite:///{self.cartella.name}/prova.db")
            async with AsyncSession(motore) as db:
                gruppo = (await db.execute(Gruppo.__table__.select().where(Gruppo.codice == "CONSULTA"))).first()
                for voce, permesso in voci.items():
                    await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == gruppo.id, GruppoVoce.voce == voce)
                                     .values(permesso=permesso))  # fmt: skip
                await db.commit()
            await motore.dispose()

        asyncio.run(imposta({"contratti.operatori": G.USA, "archivi.aggiornamenti": G.USA}))
        try:
            c = self._client("consulta")
            self.assertEqual(c.get("/api/v1/contratti/operatori/csv", base_url=ENTE).status_code, 200)
            self.assertEqual(c.post("/api/v1/contratti/contratti", base_url=ENTE, json={}).status_code, 403)
            self.assertNotEqual(c.post("/api/v1/archivi/fonti", base_url=ENTE, json={}).status_code, 403)
            self.assertEqual(c.post("/api/v1/archivi/mef/scarica", base_url=ENTE, json={}).status_code, 403)
        finally:
            asyncio.run(imposta({"contratti.operatori": G.MOSTRA, "archivi.aggiornamenti": G.MOSTRA}))
        # «Inattivo»: nemmeno le letture di una voce controllata
        asyncio.run(imposta({k: G.INATTIVO for k in G.SECONDARIE["archivi"]}))
        try:
            c = self._client("consulta")
            r = c.get("/api/v1/archivi/fonti", base_url=ENTE)
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r.get_json()["detail"], "Funzione non disponibile per il tuo gruppo")
        finally:
            asyncio.run(imposta({k: G.MOSTRA for k in G.SECONDARIE["archivi"]}))


if __name__ == "__main__":
    unittest.main()
