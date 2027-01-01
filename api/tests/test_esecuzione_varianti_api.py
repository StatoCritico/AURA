"""Procedimento → Esecuzione → Varianti via HTTP (dati inventati).
    cd api/tests && python test_esecuzione_varianti_api.py
"""

from __future__ import annotations

import asyncio
import io
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src")]

from openpyxl import load_workbook  # noqa: E402
from sqlalchemy import text, update  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.config import Settings  # noqa: E402
from common.contabilita.modelli import BozzaComputo, Prezzario, QuadroEconomico, VocePrezzario, VoceQuadro  # noqa: E402
from common.dati_ente import prova  # noqa: E402
from common.esecuzione import termini as TE  # noqa: E402
from common.modelli import leggi_modello  # noqa: E402
from common.models import Base, Bozza, Ente, EnteDominio, GruppoVoce, ModelloAtto, TipologiaAtto, User  # noqa: E402
from common.procedimento.modelli import ProcedimentoVoce  # noqa: E402
from common.tests.test_ricerca_documenti import C1, PAOLO, scrivi  # noqa: E402

PASSWORD = "Password-di-prova-1"
ENTE = "http://varianti.example.it"
U = "/api/v1/esecuzione/varianti"
UTENTI = (("admin", "ADMIN", None), ("paolo", "RUP", PAOLO), ("tecnico", "TECNICI", None), ("lettore", "VISITATORI", None))


def computo(*voci):
    return {"voci": [{"codice": c, "descrizione": f"Lavorazione {c}", "um": "m", "prezzo": p, "quantita": q} for c, p, q in voci]}


async def prepara(url: str, dominio: str, altro=None) -> None:
    from main import create_app  # noqa: F401 - registra tutte le tabelle

    motore = create_async_engine(url)
    async with motore.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    await prova.prepara(motore)
    async with async_sessionmaker(motore, expire_on_commit=False)() as db:
        ente = Ente(codice="ausl", nome="Azienda USL di Esempio", dati_json={}, moduli_json=["redazione"])
        db.add(ente)
        await db.flush()
        db.add(EnteDominio(dominio=dominio, ente_id=ente.id))
        gruppi = await G.assicura_gruppi(db, ente.id)
        for nome, gruppo, email in UTENTI:
            u = User(ente_id=ente.id, username=nome, origine="LOCALE", password_hash=pw.calcola(PASSWORD), email=email)
            G.assegna(u, gruppi[gruppo])
            db.add(u)
        await db.flush()
        for g, livello in (("RUP", G.USA), ("TECNICI", G.USA), ("VISITATORI", G.MOSTRA)):
            for voce in ("procedimento", "procedimento.esecuzione", "procedimento.fascicolo", "procedimento.fasi"):
                r = await db.execute(update(GruppoVoce).where(GruppoVoce.gruppo_id == gruppi[g].id, GruppoVoce.voce == voce).values(permesso=livello))
                if not r.rowcount:
                    db.add(GruppoVoce(gruppo_id=gruppi[g].id, voce=voce, permesso=livello))
        await db.execute(text("UPDATE contratti SET natura='lavori', importo=100000, importo_base=120000 WHERE id=1"))
        if altro:
            await altro(db, ente)
        await db.commit()
    await motore.dispose()


class Base_(unittest.TestCase):
    DOMINIO = "varianti.example.it"

    @classmethod
    async def altro(cls, db, ente):
        pass

    @classmethod
    def file(cls):
        pass

    @classmethod
    def setUpClass(cls):
        cls.cartella = tempfile.TemporaryDirectory()
        cls.radice = Path(cls.cartella.name) / "CONTRATTI"
        os.environ["AURA_ARCHIVIO_CONTRATTI"] = str(cls.radice)
        cls.url = f"sqlite+aiosqlite:///{cls.cartella.name}/prova.db"
        cls.file()
        from main import create_app

        asyncio.run(prepara(cls.url, cls.DOMINIO, cls.altro))
        cls.app = create_app(Settings(
            secondo_fattore_amministratori=False, _env_file=None, database_url=cls.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="ausl",
            llm_provider="ollama", llm_model="prova", archivio_dir=cls.cartella.name, upload_max_mb=1, rabbitmq_url="amqp://n:n@127.0.0.1:1/",
            chiave_cifratura="chiave-di-prova-dei-segreti"))  # fmt: skip

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("AURA_ARCHIVIO_CONTRATTI", None)
        cls.cartella.cleanup()

    @classmethod
    def sql(cls, comando, **valori):
        async def esegui():
            motore = create_async_engine(cls.url)
            async with motore.begin() as c:
                r = await c.execute(text(comando), valori)
                out = r.fetchall() if r.returns_rows else None
            await motore.dispose()
            return out

        return asyncio.run(esegui())

    def c(self, utente="paolo"):
        base = f"http://{self.DOMINIO}"
        c = self.app.test_client()
        self.assertEqual(c.post("/api/v1/auth/login", base_url=base, json={"username": utente, "password": PASSWORD}).status_code, 200)

        def chiama(metodo, percorso, atteso=200, **k):
            r = getattr(c, metodo)(percorso, base_url=base, **k)
            self.assertEqual(r.status_code, atteso, r.get_data()[:700].decode(errors="replace"))
            return r.get_json(silent=True) if r.is_json else r

        return chiama


class Varianti(Base_):
    @classmethod
    def file(cls):
        scrivi(cls.radice, f"{C1}/43_Varianti/Perizia.pdf", b"%PDF-1.4 perizia")

    @classmethod
    async def altro(cls, db, ente):
        p = Prezzario(ente_id=ente.id, nome="Nuovi prezzi", tipo="nuovi_prezzi", contratto_id=1)
        db.add(p)
        await db.flush()
        np = VocePrezzario(prezzario_id=p.id, codice="NP.01", chiave="NP.01", descrizione="Voce nuova", um="m", prezzo=Decimal(7), analisi={"righe": []})
        prima = BozzaComputo(ente_id=ente.id, contratto_id=1, prezzario_id=p.id, titolo="Progetto", dati=computo(("A", "10", "1000")))
        dopo = BozzaComputo(ente_id=ente.id, contratto_id=1, prezzario_id=p.id, titolo="Variante", dati=computo(("A", "10", "1500"), ("NP.01", "7", "100")))
        altrui = BozzaComputo(ente_id=ente.id, contratto_id=2, prezzario_id=p.id, titolo="Altro contratto", dati=computo(("A", "10", "1")))
        q1 = QuadroEconomico(ente_id=ente.id, contratto_id=1, versione=1, nome="Affidamento", fase="affidamento", vigente=False)
        q2 = QuadroEconomico(ente_id=ente.id, contratto_id=1, versione=2, nome="Variante n. 1", fase="variante", vigente=True)
        atto = Bozza(ente_id=ente.id, modello_id=await modello(db, ente), contratto_id="1", tipologia_atto="CERTIFICATO", oggetto="Approvazione della variante", owner_id=(await _utente(db, "paolo")))
        db.add_all([np, prima, dopo, altrui, q1, q2, atto])
        db.add(ProcedimentoVoce(ente_id=ente.id, contratto_id="1", tipo="variante", numero="1", importo=Decimal("5130.00")))
        await db.flush()
        for q, a, b in ((q1, 100000, 20000), (q2, 105130, 14870)):
            db.add_all([VoceQuadro(quadro_id=q.id, codice="A1", descrizione="Lavori", importo=Decimal(a), aliquota_iva=Decimal(0), contrattuale=True),
                        VoceQuadro(quadro_id=q.id, codice="B1", sezione="B", descrizione="Imprevisti", importo=Decimal(b), aliquota_iva=Decimal(0))])  # fmt: skip
        cls.id = {"np": np.id, "prima": prima.id, "dopo": dopo.id, "altrui": altrui.id, "quadro": q2.id, "atto": atto.id}

    def test_1_vuoto_e_opzioni(self):
        a = self.c()
        r = a("get", f"{U}/1")
        self.assertEqual((r["modifiche"], r["riepilogo"]["iniziale"], r["contabilita"]["varianti"], r["modificabile"]), ([], "100000.00", "5130.00", True))
        self.assertEqual(r["confronto"]["esito"], "diversi")
        self.assertEqual(len(r["tipi"]), 8)
        o = a("get", f"{U}/1/opzioni")
        self.assertEqual({x["nome"] for x in o["computi"]}, {"Progetto", "Variante"})
        self.assertEqual(([x["codice"] for x in o["nuovi_prezzi"]], [x["percorso"] for x in o["file"]], len(o["quadri"]), len(o["atti"])), (["NP.01"], ["43_Varianti/Perizia.pdf"], 2, 1))
        a("get", f"{U}/999", 404)

    def test_2_raffronto(self):
        a = self.c()
        q = {"prima_tipo": "bozza", "prima_id": self.id["prima"], "dopo_tipo": "bozza", "dopo_id": self.id["dopo"], "ribasso": "10"}
        r = a("get", f"{U}/1/raffronto", query_string=q)
        self.assertEqual((r["lordo_piu"], r["in_piu"], r["in_meno"], r["voci_nuove"]), ("5700.00", "5130.00", "0.00", 1))
        self.assertEqual({x["codice"]: x["con_analisi"] for x in r["righe"]}, {"A": False, "NP.01": True})
        r = a("get", f"{U}/1/raffronto", query_string={**q, "ribasso": ""})
        self.assertIsNone(r["in_piu"])
        self.assertTrue(any("ribasso" in x for x in r["avvisi"]))
        a("get", f"{U}/1/raffronto", 422, query_string={**q, "ribasso": "100"})
        a("get", f"{U}/1/raffronto", 422, query_string={**q, "ribasso": "dieci"})
        a("get", f"{U}/1/raffronto", 404, query_string={**q, "dopo_id": self.id["altrui"]})
        a("get", f"{U}/1/raffronto", 422, query_string={**q, "prima_id": ""})

    def test_3_vita_di_una_modifica(self):
        a = self.c()
        corpo = {"tipo": "imprevista", "titolo": " Rinvenimento di una vasca ", "in_piu": "5130.00", "ribasso": "10", "giorni": 20,
                 "prima_tipo": "bozza", "prima_id": self.id["prima"], "dopo_tipo": "bozza", "dopo_id": self.id["dopo"], "quadro_id": self.id["quadro"],
                 "atti": [{"tipo": "atto", "id": self.id["atto"]}, {"tipo": "file", "percorso": "43_Varianti/Perizia.pdf"}], "nuovi_prezzi": [self.id["np"]]}  # fmt: skip
        for sbagliata in ({"stato": "approvata"}, {"stato": "sottoscritta", "data_approvazione": "2026-10-01"}, {"in_meno": "-1"}, {"titolo": "  "}, {"dopo_id": self.id["altrui"]},
                          {"quadro_id": "x"}, {"atti": [{"tipo": "atto", "id": "x"}]}, {"atti": [{"tipo": "file", "percorso": "../../fuori.pdf"}]},
                          {"atti": [{"tipo": "file", "percorso": "43_Varianti/Non c'è.pdf"}]}, {"nuovi_prezzi": [999]}, {"tipo": "altro"},
                          {"data_proposta": "2026-10-02", "data_approvazione": "2026-10-01"}, {"in_piu": "1.234"}):  # fmt: skip
            a("post", f"{U}/1", 422, json={**corpo, **sbagliata})
        x = a("post", f"{U}/1", 201, json=corpo)
        self.assertEqual((x["numero"], x["titolo"], x["netto"], x["percentuale"], x["versione"], x["stato"]), (1, "Rinvenimento di una vasca", "5130.00", "5.13", 1, "istruttoria"))
        self.assertEqual({k: (v["nel_quadro"], v["uguali"]) for k, v in {"q": x["importo_quadro"]}.items()}, {"q": ("5130.00", True)})
        self.assertEqual({v["codice"]: v["esito"] for v in x["verifiche"]}["quadro"], "rispettata")
        self.assertEqual([y["presente"] for y in x["atti"]], [True, True])
        a("post", f"{U}/1", 409, json={**corpo, "numero": 1})
        url = f"{U}/1/modifiche/{x['id']}"
        with mock.patch.object(TE, "termini", _termini):
            r = a("get", f"{U}/1")
            self.assertEqual((r["termini"]["da_registrare"], r["termini"]["scadenza_proposta"]), (0, None))  # non ancora approvata
            y = a("put", url, json={**corpo, "stato": "approvata", "data_approvazione": "2026-10-01", "versione": 1})
            r = a("get", f"{U}/1")
        self.assertEqual((r["termini"]["da_registrare"], r["termini"]["scadenza_proposta"], r["termini"]["scadenza"]), (15, "2027-01-16", "2027-01-01"))
        self.assertEqual((r["confronto"]["esito"], r["a_mano"][0]["modifica"]), ("uguali", 1))
        self.assertTrue(any("scritta a mano" in v for v in r["avvisi"]))
        self.assertEqual((r["riepilogo"]["approvate"], r["riepilogo"]["aggiornato"]), ("5130.00", "105130.00"))  # la voce a mano non si somma
        self.assertEqual({v["codice"]: v["esito"] for v in y["verifiche"]}["autorizzazione"], "rispettata")
        a("put", url, 409, json={**corpo, "versione": 1})
        self.assertEqual(self.sql("SELECT importo FROM contratti WHERE id=1")[0][0], 100000)
        # documenti
        w = load_workbook(io.BytesIO(a("get", f"{url}/documento/scheda", query_string={"formato": "xlsx"}).data))
        testi = [str(c.value) for riga in w.active.iter_rows() for c in riga if c.value is not None]
        self.assertTrue(any("la valutazione è del RUP" in t for t in testi) and "NP.01" in testi)
        self.assertEqual(a("get", f"{url}/documento/raffronto", query_string={"formato": "xlsx"}).data[:2], b"PK")
        a("get", f"{url}/documento/altro", 404, query_string={"formato": "xlsx"})
        a("get", f"{url}/documento/scheda", 422, query_string={"formato": "doc"})
        # file caricato: nella fase giusta, senza sovrascrivere
        z = a("post", f"{url}/file", 201, data={"file": (io.BytesIO(b"%PDF-1.4 nuova"), "Perizia.pdf")})
        self.assertEqual((z["atti"][-1]["percorso"], z["versione"]), ("43_Varianti/Perizia (2).pdf", 3))
        a("post", f"{url}/file", 422, data={"file": (io.BytesIO(b"MZ"), "virus.exe")})
        a("post", f"{url}/file", 422, data={"file": (io.BytesIO(b"non pdf"), "falso.pdf")})
        a("post", f"{url}/file", 413, data={"file": (io.BytesIO(b"%PDF-" + b"x" * 1100000), "grande.pdf")})
        # un collegamento sparito non impedisce di salvare
        self.sql("UPDATE contab_bozze SET eliminato_il='2026-12-01' WHERE id=:i", i=self.id["prima"])
        a("get", f"{url}/documento/raffronto", 404, query_string={"formato": "xlsx"})
        a("put", url, json={**corpo, "stato": "respinta", "versione": 3})
        self.assertEqual(a("get", f"{U}/1")["riepilogo"]["approvate"], "0")
        a("delete", url, 204)
        a("get", url, 404)
        self.assertEqual(a("post", f"{U}/1", 201, json={"tipo": "opzione", "titolo": "x"})["numero"], 1)
        self.assertIn("ELIMINATA", {r[0] for r in self.sql("SELECT azione FROM audit_log WHERE entita='esec_varianti'")})

    def test_4_permessi(self):
        paolo, tecnico, lettore = self.c(), self.c("tecnico"), self.c("lettore")
        x = paolo("post", f"{U}/1", 201, json={"tipo": "quinto", "titolo": "Aumento", "in_piu": "100"})
        url, m = f"{U}/1/modifiche/{x['id']}", {"tipo": "quinto", "titolo": "Aumento", "versione": 1}
        paolo("post", f"{U}/5", 403, json={"tipo": "quinto", "titolo": "Non mio"})
        paolo("get", f"{U}/2/modifiche/{x['id']}", 404)
        for chi in (tecnico, lettore):  # «Usa» senza il contratto, e «Mostra»
            self.assertFalse(chi("get", f"{U}/1")["modificabile"])
            chi("put", url, 403, json=m)
            chi("delete", url, 403)
            chi("post", f"{url}/file", 403, data={"file": (io.BytesIO(b"%PDF-1"), "a.pdf")})
        lettore("get", f"{url}/documento/scheda", 403, query_string={"formato": "xlsx"})
        tecnico("get", f"{url}/documento/scheda", query_string={"formato": "xlsx"})
        self.sql("UPDATE gruppo_voci SET permesso='inattivo' WHERE voce='procedimento.esecuzione' AND permesso='mostra'")
        self.c("lettore")("get", f"{U}/1", 403)


async def modello(db, ente) -> str:
    """Un modello di atto, che ogni atto deve avere."""
    db.add(TipologiaAtto(codice="CERTIFICATO", descrizione="Certificato"))
    sorgente = (RADICE / "pacchetto/aura_certificati/modelli/aura_certificato_regolare_esecuzione.yaml").read_text()
    m = leggi_modello(sorgente)
    x = ModelloAtto(ente_id=ente.id, codice=m.definizione.codice, titolo=m.definizione.titolo, provvedimento=m.definizione.provvedimento,
                    tipologia_atto="CERTIFICATO", definizione_json=m.definizione.model_dump(mode="json", by_alias=True), sorgente=sorgente)  # fmt: skip
    db.add(x)
    await db.flush()
    return x.id


async def _utente(db, nome):
    from sqlalchemy import select

    return await db.scalar(select(User.id).where(User.username == nome))


async def _termini(_db, _ente, _contratto):
    return TE.Termini(scadenza=date(2027, 1, 1), giorni_proroga=5)


if __name__ == "__main__":
    unittest.main()
