"""Garanzie e polizze via HTTP (31/12/2026), dati inventati: registro e importazione dal foglio dell'ufficio (codice o CIG), calcoli, avvisi, lettere, esame di una
polizza con il worker e il modello finto, permessi.

    cd api/tests && python test_garanzie_api.py
"""

from __future__ import annotations

import asyncio
import io
import sys
import tempfile
import textwrap
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from openpyxl import Workbook  # noqa: E402
from sqlalchemy import select, text, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

from common.config import Settings  # noqa: E402
from common.contabilita.modelli import Sal  # noqa: E402
from common.dati_ente.modelli import Cig, Contratto, Operatore  # noqa: E402
from common.garanzie.scadenze import scadenze  # noqa: E402
from common.garanzie.segnali import segnali  # noqa: E402
from common.models import Ente, GruppoVoce  # noqa: E402
from common.tests import fatture_finte as X  # noqa: E402
from common.tests.test_garanzie import POLIZZA, ModelloFinto  # noqa: E402

G, P = "/api/v1/garanzie", "/api/v1/patrimonio"
FINE = date.today() + timedelta(days=200)


class DocumentiFinti:
    async def converti(self, contenuto, nome, formato):
        return f"{formato}:".encode() + contenuto

    async def close(self):
        pass


def _pdf(testo: str) -> bytes:
    return X.pdf("\n".join(x for r in testo.replace("€", "euro").split("\n") for x in textwrap.wrap(r, 95)))


class GaranzieApi(unittest.TestCase):
    def setUp(self):
        from main import create_app

        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.url = f"sqlite+aiosqlite:///{self.cartella.name}/prova.db"
        prepara_db(self.url)
        self.c1, self.c2, self.codice1 = asyncio.run(self._dati())
        self.permesso("usa")
        self.impostazioni = Settings(
            _env_file=None, database_url=self.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="ausl", llm_provider="ollama", llm_model="prova",
            archivio_dir=self.cartella.name, upload_max_mb=5)  # fmt: skip
        app = create_app(self.impostazioni)
        app.state.documenti = DocumentiFinti()
        self.c = app.test_client()
        self.ok(self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD}))

    async def _sessione(self, fai):
        motore = create_async_engine(self.url)
        try:
            async with AsyncSession(motore, expire_on_commit=False) as s:
                r = await fai(s)
                await s.commit()
                return r
        finally:
            await motore.dispose()

    async def _dati(self):
        async def fai(s):
            impresa = Operatore(denominazione="Impresa Esempio S.r.l.", tipo="impresa", partita_iva=X.PIVA_IMPRESA)
            s.add(impresa)
            await s.flush()
            ids = (await s.execute(text("SELECT id FROM contratti WHERE padre_id IS NULL AND categoria <> 'U' ORDER BY id LIMIT 2"))).scalars().all()
            for i, cig in zip(ids, (X.CIG1, X.CIG2), strict=True):
                await s.execute(update(Contratto).where(Contratto.id == i).values(
                    titolo="Rifacimento della copertura della palazzina Prova", operatore_id=impresa.id, cig=cig, natura="lavori", stato="esecuzione", importo=300000, importo_base=320000,
                    importo_opzioni=None, data_avvio_procedura=date(2026, 2, 1), codice_appalti_id=None, data_fine=FINE, tipo_contratto_id=None))  # fmt: skip
                s.add(Cig(contratto_id=i, cig=cig, stato="attivo", tipo="principale"))
            await s.execute(text("DELETE FROM contratti_storico"))
            ente = await s.scalar(select(Ente).where(Ente.codice == "ausl"))
            ente.nome, self.ente = "Azienda Sanitaria di Prova", ente.id
            return ids[0], ids[1], await s.scalar(select(Contratto.codice).where(Contratto.id == ids[0]))

        return await self._sessione(fai)

    def permesso(self, livello: str) -> None:
        async def fai(s):
            from aiuti_gruppi import abilita_tecnici

            await abilita_tecnici(s, ("contratti",))
            await s.execute(update(GruppoVoce).where(GruppoVoce.voce == "contratti.garanzie").values(permesso=livello))

        asyncio.run(self._sessione(fai))

    def ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True)[:600])
        return r.get_json(silent=True)

    def get(self, percorso, stato=200):
        return self.ok(self.c.get(percorso, base_url=ENTE), stato)

    def post(self, percorso, corpo=None, stato=200):
        return self.ok(self.c.post(percorso, base_url=ENTE, json=corpo or {}), stato)

    def carica(self, percorso, contenuto, nome, stato=200, **campi):
        return self.ok(self.c.post(percorso, base_url=ENTE, data={"file": (io.BytesIO(contenuto), nome), **campi}, content_type="multipart/form-data"), stato)

    def foglio(self, *righe) -> bytes:
        w = Workbook()
        for r in righe:
            w.active.append(r)
        b = io.BytesIO()
        w.save(b)
        return b.getvalue()

    def nuova(self, **k):
        return self.post(f"{P}/garanzie", {"contratto_id": self.c1, "tipo": "Definitiva", "garante": "Assicurazioni Prova", "numero": "A1", "importo_prestato": 12000} | k, 201)["id"]

    def test_registro_calcoli_avvisi_e_lettere(self):
        avvisi = {(r["contratto_id"], r["codice"], r["tipo"]) for r in self.get(f"{G}/controlli")["righe"]}
        self.assertIn((self.c1, "da_valutare", "Definitiva"), avvisi)  # sotto soglia: da valutare, non «manca»
        foglio = self.foglio(["Codice contratto", "CIG", "Tipo garanzia", "Compagnia", "N. polizza", "Importo garantito", "Data scadenza"],
                             [self.codice1, None, "definitiva", "Assicurazioni Prova", "A1", 12000, FINE - timedelta(days=30)], [None, X.CIG2, "Definitiva", "Banca Esempio", 77, 15000, None])  # fmt: skip
        r = self.carica(f"{P}/garanzie/importa", foglio, "garanzie.xlsx", conferma="1")
        self.assertTrue(r["applicata"], r)
        self.assertEqual([x["campi"]["contratto_id"] for x in r["nuove"]], [self.c1, self.c2])
        r = self.carica(f"{P}/garanzie/importa", self.foglio(["Contratto", "Tipo"], ["99Z99", "Definitiva"]), "garanzie.xlsx")
        self.assertIn("«99Z99» non trovato", r["errori"][0]["messaggio"])
        righe = {x["contratto_id"]: x for x in self.get(f"{G}/calcoli")["righe"]}
        x = righe[self.c1]
        self.assertEqual((x["dovuto"], x["prestato"], x["differenza"]), (15000.0, 12000.0, -3000.0))
        self.assertIn("art. 53", x["norma"])
        self.assertEqual(righe[self.c2]["differenza"], 0)
        avvisi = {(r["codice"], r["contratto_id"]): r for r in self.get(f"{G}/controlli?gravita=alta")["righe"]}
        self.assertEqual(avvisi["insufficiente", self.c1]["mancano"], 3000.0)
        self.assertIn(("scade_prima", self.c1), avvisi)
        self.assertFalse([k for k in avvisi if k[1] == self.c2])
        lettera = self.get(f"{G}/integrazione?contratto_id={self.c1}&tipo=Definitiva")
        self.assertIn("Importo da integrare: 3.000,00 €", lettera["testo"])
        self.get(f"{G}/integrazione?contratto_id={self.c2}&tipo=Definitiva", 409)
        r = self.c.post(f"{G}/documento", base_url=ENTE, json={"titolo": lettera["titolo"], "testo": lettera["testo"], "formato": "docx"})
        self.assertIn(b"docx:", self.assertEqual(r.status_code, 200) or r.data)
        self.assertEqual(self.get(f"{G}/dovuto?contratto_id={self.c1}&tipo=CAR%20e%20RCT")["massimale_dovuto"], 500000.0)
        self.get(f"{G}/{x['id']}/svincolo", 409)  # nessun SAL

        async def sal(s):
            s.add_all([Sal(ente_id=self.ente, contratto_id=self.c1, numero=n, totale=t, data=date(2026, 10, n)) for n, t in ((1, 60000), (2, 150000))])

        asyncio.run(self._sessione(sal))
        s = self.get(f"{G}/{x['id']}/svincolo")
        self.assertEqual((s["da_svincolare"], s["resta"]), (6000.0, 6000.0))
        self.assertIn("150.000,00 €", s["testo"])

        async def contratti(s):
            scad = await scadenze(s, s, self.ente, 365)
            segn = await segnali(s, s, self.ente, [self.c1, self.c2])
            return scad, segn

        scad, segn = asyncio.run(self._sessione(contratti))
        self.assertEqual([(s.contratto_id, s.data, s.peso) for s in scad], [(self.c1, FINE - timedelta(days=30), "alto")])
        self.assertEqual(segn[self.c1][0].livello, "rosso")
        self.assertIn(segn[self.c2][0].livello, ("verde", "non_valutabile"))

    def test_regole_della_griglia(self):
        self.post(f"{P}/garanzie", {"contratto_id": self.c1, "stato": "Non richiesta"}, 409)
        self.post(f"{P}/garanzie", {"contratto_id": self.c1, "stato": "Non richiesta", "note": "Motivata in determina"}, 201)
        self.assertFalse([r for r in self.get(f"{G}/controlli?contratto_id={self.c1}")["righe"] if r["tipo"] == "Definitiva"])

    def esegui_worker(self, llm=None):
        sys.path.append(str(RADICE / "worker" / "src"))
        import garanzie as lavori

        async def fai():
            motore = create_async_engine(self.url)
            f = async_sessionmaker(motore, expire_on_commit=False)
            w = lavori.LavoriGaranzie(f, llm, SimpleNamespace(archivio_dir=self.cartella.name, worker_max_tentativi=2, chiave_cifratura="x" * 32, rag_conversione_timeout=5))
            for i in await w.fermi(timedelta(seconds=-5)):
                await w.elabora(i)
            await motore.dispose()

        asyncio.run(fai())

    def test_esame(self):
        polizza = _pdf("\n".join(POLIZZA).replace("15.000,00", "12.000,00"))
        self.carica(f"{G}/esami", b"non un pdf", "x.pdf", 422, contratto_id=str(self.c1))
        self.carica(f"{G}/esami", polizza, "x.pdf", 404, contratto_id="99999")
        e = self.carica(f"{G}/esami", polizza, "polizza prova.pdf", 202, contratto_id=str(self.c1))
        self.assertEqual(e["stato"], "in_coda")
        self.post(f"{G}/esami/{e['id']}/registra", {"tipo": "Definitiva"}, 409)
        llm = ModelloFinto({"chi è il garante": {"garante": {"valore": "Assicurazioni Prova S.p.A.", "frase": "Garante: Assicurazioni Prova S.p.A.", "pagina": 1}}})
        self.esegui_worker(llm)
        r = self.get(f"{G}/esami/{e['id']}")
        self.assertEqual(r["stato"], "completato", r)
        punti = {p["codice"]: p for p in r["esito"]["punti"]}
        self.assertEqual({k: punti[k]["colore"] for k in ("cig", "importo", "escussione", "art1957", "pagamento", "beneficiario", "firma")},
                         {"cig": "verde", "importo": "rosso", "escussione": "verde", "art1957": "verde", "pagamento": "verde", "beneficiario": "verde", "firma": "da_controllare"})  # fmt: skip
        self.assertEqual(r["esito"]["dati"]["garante"]["origine"], "modello")
        self.assertIn("15.000,00 €", self.get(f"{G}/esami/{e['id']}/richiesta")["testo"])
        pdf = self.c.get(f"{G}/esami/{e['id']}/file", base_url=ENTE)
        self.assertTrue(pdf.data.startswith(b"%PDF") and "inline" in pdf.headers["Content-Disposition"])
        proposta = {k: v for k, v in r["proposta"].items() if k not in ("contratto_id", "stato")}
        fatto = self.post(f"{G}/esami/{e['id']}/registra", {**proposta, "note": "Da integrare"})
        self.assertTrue(fatto["nuova"])
        riga = self.get(f"{P}/garanzie/{fatto['garanzia_id']}")["riga"]
        self.assertEqual((riga["importo_prestato"], riga["numero"], riga["contratto_id"], riga["controllo"]), (12000.0, "AB-2026/771", self.c1, "Da fare"))
        # l'esito resta collegato alla garanzia; un altro esame dalla riga la aggiorna
        self.assertEqual([x["id"] for x in self.get(f"{G}/esami?garanzia_id={fatto['garanzia_id']}")["esami"]], [e["id"]])
        self.ok(self.c.delete(f"{G}/esami/{e['id']}", base_url=ENTE), 409)
        e2 = self.carica(f"{G}/esami", _pdf("\n".join(POLIZZA)), "appendice.pdf", 202, garanzia_id=str(fatto["garanzia_id"]))
        self.esegui_worker()
        r = self.get(f"{G}/esami/{e2['id']}")
        self.assertEqual({p["codice"]: p["colore"] for p in r["esito"]["punti"]}["importo"], "verde")
        self.assertFalse(self.post(f"{G}/esami/{e2['id']}/registra", {"tipo": "Definitiva", "importo_prestato": "15.000,00", "scadenza": "31/12/2030"})["nuova"])
        self.assertEqual(self.get(f"{P}/garanzie/{fatto['garanzia_id']}")["riga"]["importo_prestato"], 15000.0)

    def test_permessi(self):
        id_ = self.nuova()
        self.permesso("mostra")
        for p in ("calcoli", "controlli", "esami", f"dovuto?contratto_id={self.c1}"):
            self.get(f"{G}/{p}")
        self.get(f"{G}/calcoli?formato=xlsx", 403)
        self.post(f"{G}/documento", {"titolo": "x", "testo": "x"}, 403)
        self.carica(f"{G}/esami", b"x", "x.pdf", 403, contratto_id=str(self.c1))
        self.ok(self.c.patch(f"{P}/garanzie/{id_}", base_url=ENTE, json={"numero": "2"}), 403)
        self.permesso("inattivo")
        self.get(f"{G}/calcoli", 403)
        self.get(f"{P}/garanzie", 403)


if __name__ == "__main__":
    unittest.main()
