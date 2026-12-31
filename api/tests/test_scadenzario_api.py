"""Scadenzario e cruscotto via HTTP (31/12/2026), dati inventati sul campione in SQLite: permessi riga per riga, assegnazione, rinvio, scadenze a
mano, impostazioni, semafori, esportazioni.

    cd api/tests && python test_scadenzario_api.py
"""

from __future__ import annotations

import asyncio
import io
import sys
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from openpyxl import load_workbook  # noqa: E402
from sqlalchemy import select, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

from auth import password as pw  # noqa: E402
from common import gruppi as G  # noqa: E402
from common.affitti.modelli import LocazioneAttiva  # noqa: E402
from common.config import Settings  # noqa: E402
from common.contabilita.modelli import Sal  # noqa: E402
from common.cruscotto import dati as CD  # noqa: E402
from common.dati_ente.modelli import Contratto  # noqa: E402
from common.models import AuditLog, Ente, GruppoVoce, User  # noqa: E402
from common.scadenzario import raccolta as SR  # noqa: E402

S, C = "/api/v1/scadenzario", "/api/v1/cruscotto"
OGGI = date.today()


def fra(n: int) -> date:
    return OGGI + timedelta(days=n)


class Api(unittest.TestCase):
    def setUp(self):
        from main import create_app

        SR.azzera()
        CD.azzera()
        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.url = f"sqlite+aiosqlite:///{self.cartella.name}/prova.db"
        prepara_db(self.url)
        self.app = create_app(Settings(_env_file=None, database_url=self.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="ausl", llm_provider="ollama", llm_model="prova",
                                       archivio_dir=self.cartella.name, upload_max_mb=5, secondo_fattore_amministratori=False))  # fmt: skip
        self.id = {}

        async def dati(db):
            ente = await db.scalar(select(Ente).where(Ente.codice == "ausl"))
            await db.execute(update(Contratto).values(data_fine=None, stato="chiusura"))
            uno, due = (await db.scalars(select(Contratto.id).where(Contratto.tipo_contratto_id.is_distinct_from(1), Contratto.categoria != "U").order_by(Contratto.id).limit(2))).all()
            rup = await db.scalar(select(Contratto.rup_email).where(Contratto.rup_email.is_not(None)).limit(1))
            await db.execute(update(Contratto).where(Contratto.id == uno).values(stato="esecuzione", data_fine=fra(-10), importo=1000, rup_email=rup, categoria="L"))
            await db.execute(update(Contratto).where(Contratto.id == due).values(stato="esecuzione", importo=500))
            db.add_all([LocazioneAttiva(sede_id=9, controparte="Bar Prova", data_decorrenza=fra(-900), data_scadenza=fra(20)), Sal(ente_id=ente.id, contratto_id=uno, numero=1, totale=Decimal(400))])
            gruppi = await G.assicura_gruppi(db, ente.id)
            for nome, gruppo, email in (("altro", "ENERGIA", "altro@example.it"), ("rup", "TECNICI", rup), ("capo", "ADMIN", "capo@example.it")):
                u = User(ente_id=ente.id, username=nome, nome_completo=nome.capitalize(), email=email, origine="LOCALE", password_hash=pw.calcola(PASSWORD), ruoli=[])
                G.assegna(u, gruppi[gruppo])
                db.add(u)
                await db.flush()
                self.id[nome] = u.id
            self.id |= {"uno": uno, "due": due, "tecnico": await db.scalar(select(User.id).where(User.username == "tecnico", User.ente_id == ente.id))}
            await db.commit()

        self.nel_db(dati)
        self.permessi("TECNICI", {"affitti.attive": "usa", "contratti.contratti": "mostra", "programmazione.cruscotto": "mostra"})
        self.permessi("ENERGIA", {})
        self.c = self.entra("tecnico")

    def nel_db(self, f):
        async def fai():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as db:
                r = await f(db)
            await motore.dispose()
            return r

        return asyncio.run(fai())

    def permessi(self, gruppo: str, voci: dict[str, str]) -> None:
        """Il gruppo ha solo questi permessi."""

        async def scrivi(db):
            ente = await db.scalar(select(Ente).where(Ente.codice == "ausl"))
            g = (await G.assicura_gruppi(db, ente.id))[gruppo]
            for gv in (await db.scalars(select(GruppoVoce).where(GruppoVoce.gruppo_id == g.id))).all():
                gv.permesso = voci.get(gv.voce, G.INATTIVO)
            await db.commit()

        self.nel_db(scrivi)

    def entra(self, nome: str):
        c = self.app.test_client()
        self.assertEqual(c.post("/api/v1/auth/login", base_url=ENTE, json={"username": nome, "password": PASSWORD}).status_code, 200)
        return c

    def fai(self, metodo: str, percorso: str, corpo=None, stato=200, c=None):
        r = getattr(c or self.c, metodo)(percorso, base_url=ENTE, **({} if corpo is None else {"json": corpo}))
        self.assertEqual(r.status_code, stato, r.get_data()[:500])
        return r.get_json(silent=True) if r.is_json else r.get_data()

    def test_permessi_assegnazione_rinvio(self):
        r = self.fai("get", f"{S}?vista=30")
        self.assertEqual({x["area"] for x in r["scadenze"]}, {"Affitti"})
        self.assertEqual((r["conti"]["scadute"] >= 1, r["non_letti"], r["puo_scrivere"], r["amministratore"]), (True, [], True, False))
        affitto = next(x for x in r["scadenze"] if x["titolo"] == "Fine del contratto")
        self.assertTrue(affitto["percorso"].startswith("/vai/affitti/locazioni-attive/contratti?id="))
        (contratto,) = [x for x in self.fai("get", f"{S}?vista=scadute&area=Contratti")["scadenze"]]
        self.assertEqual((contratto["giorni"], contratto["modificabile"], contratto["responsabile"]), (-10, False, "Rup"))
        self.assertEqual(self.fai("get", f"{S}?vista=180", c=self.entra("altro"))["totale"], 0)  # nessuna scheda: nessuna riga
        self.assertEqual(self.app.test_client().get(S, base_url=ENTE).status_code, 401)
        quale = {k: affitto[k] for k in ("fonte", "chiave")}
        # assegnare: serve «Usa» e una persona che veda la scheda
        self.fai("put", f"{S}/persone", {k: contratto[k] for k in quale} | {"responsabile_id": self.id["rup"]}, 403)
        self.fai("put", f"{S}/persone", quale | {"responsabile_id": self.id["altro"]}, 422)
        self.fai("put", f"{S}/persone", quale | {"responsabile_id": self.id["rup"], "sostituto_id": self.id["rup"]}, 422)
        x = self.fai("put", f"{S}/persone", quale | {"responsabile_id": self.id["rup"], "sostituto_id": self.id["tecnico"]})
        self.assertEqual((x["responsabile"], x["sostituto"], x["mia"]), ("Rup", "tecnico", True))
        self.assertEqual([y["chiave"] for y in self.fai("get", f"{S}?vista=180&mie=1")["scadenze"]], [affitto["chiave"]])
        nomi = {p["nome"] for p in self.fai("get", f"{S}/persone?voce=affitti.attive")["persone"]}
        self.assertEqual(nomi, {"tecnico", "Rup", "Capo"})
        self.fai("get", f"{S}/persone", stato=403, c=self.entra("altro"))
        # rinvio: con motivo e data futura, la data di legge resta
        self.fai("put", f"{S}/rinvio", quale | {"al": fra(40).isoformat()}, 422)
        self.fai("put", f"{S}/rinvio", quale | {"al": OGGI.isoformat(), "motivo": "x"}, 422)
        x = self.fai("put", f"{S}/rinvio", quale | {"al": fra(40).isoformat(), "motivo": "Trattativa in corso"})
        self.assertEqual((x["data"], x["rinvio"]["al"], x["rinvio"]["attivo"], x["responsabile"]), (affitto["data"], fra(40).isoformat(), True, "Rup"))
        self.assertIsNone(self.fai("put", f"{S}/rinvio", quale)["rinvio"])
        self.fai("put", f"{S}/rinvio", {"fonte": "affitti", "chiave": "inventata"}, 404)
        self.assertEqual(self.nel_db(lambda db: db.scalar(select(AuditLog.azione).order_by(AuditLog.id.desc()).limit(1))), "RINVIO")
        # quando il dato cambia si chiude da sola
        async def chiudi(db):
            await db.execute(update(LocazioneAttiva).values(data_scadenza=fra(2000)))
            await db.commit()
        self.nel_db(chiudi)
        self.assertNotIn(affitto["chiave"], [y["chiave"] for y in self.fai("get", f"{S}?vista=180&aggiorna=1")["scadenze"]])

    def test_libere_viste_esportazione(self):
        base = {"data": fra(5).isoformat(), "titolo": "Rinnovo della firma digitale"}
        self.fai("post", f"{S}/libere", base, 403, self.entra("altro"))
        self.fai("post", f"{S}/libere", base | {"voce": "contratti.contratti"}, 403)  # lì ha solo «Mostra»
        self.fai("post", f"{S}/libere", base | {"voce": "home"}, 422)
        x = self.fai("post", f"{S}/libere", base | {"peso": "alto", "sostituto_id": self.id["altro"]}, 201)
        self.assertEqual((x["libera"], x["responsabile"], x["mia"], x["peso"]), (True, "tecnico", True, "alto"))
        altro, rup = self.entra("altro"), self.entra("rup")
        self.assertEqual([y["titolo"] for y in self.fai("get", f"{S}?vista=7", c=altro)["scadenze"]], [base["titolo"]])
        self.fai("put", f"{S}/libere/{x['chiave']}", base, 404, rup)
        self.fai("put", f"{S}/libere/{x['chiave']}", base | {"titolo": "Firma digitale", "data": fra(1).isoformat()})
        mese = fra(1).isoformat()[:7]
        self.assertIn("Firma digitale", [y["titolo"] for y in self.fai("get", f"{S}?mese={mese}")["scadenze"]])
        self.fai("get", f"{S}?mese=2026-13", stato=422)
        self.fai("get", f"{S}?vista=45", stato=422)
        foglio = load_workbook(io.BytesIO(self.fai("get", f"{S}/esporta?vista=180&formato=xlsx"))).active
        che_cosa = [r[2] for r in foglio.iter_rows(min_row=2, values_only=True)]
        self.assertIn("Firma digitale", che_cosa)
        self.assertIn("Fine del contratto", che_cosa)
        self.fai("get", f"{S}/esporta?formato=csv", stato=403, c=self.entra("rup") if not self.permessi("TECNICI", {"contratti.contratti": "mostra"}) else None)
        self.fai("post", f"{S}/libere/{x['chiave']}/chiudi", {"nota": "Fatto"}, 204)
        self.assertEqual(self.fai("get", f"{S}?vista=180&area=Scritte a mano")["totale"], 0)
        (chiusa,) = self.fai("get", f"{S}?chiuse=1")["scadenze"]
        self.assertEqual((chiusa["chiusa_da"], chiusa["chiusura_nota"]), ("tecnico", "Fatto"))
        self.fai("post", f"{S}/libere/{x['chiave']}/riapri", {}, 204)
        self.assertEqual(self.fai("get", f"{S}?vista=180&area=Scritte a mano")["totale"], 1)

    def test_impostazioni(self):
        self.fai("get", f"{S}/impostazioni", stato=403)
        capo = self.entra("capo")
        self.assertEqual({k: v for k, v in self.fai("get", f"{S}/impostazioni", c=capo).items() if k in ("email_unica", "solleciti")}, {"email_unica": False, "solleciti": False})
        self.assertTrue(self.fai("put", f"{S}/impostazioni", {"email_unica": True, "solleciti": False}, c=capo)["email_unica"])

    def test_cruscotto(self):
        r = self.fai("get", C)
        self.assertEqual((r["totale"], r["indicatori"]["in_ritardo"], r["indicatori"]["importo"], r["indicatori"]["contabilizzato"]), (2, 1, "1500.00", "400.00"))
        primo, secondo = r["contratti"]
        self.assertEqual((primo["id"], primo["peggiore"], primo["semafori"]["tempi"]["livello"]), (self.id["uno"], "rosso", "rosso"))
        self.assertIn("Fine passata da 10 giorni", primo["semafori"]["tempi"]["motivo"])
        self.assertEqual([secondo["semafori"][a]["livello"] for a in ("tempi", "costi")], ["non_valutabile"] * 2)
        self.assertTrue(primo["percorso"].startswith("/vai/contratti/contratti/"))  # il gruppo non vede Procedimento
        self.assertEqual(self.fai("get", f"{C}?semaforo=tempi:rosso")["totale"], 1)
        self.assertEqual(self.fai("get", f"{C}?rup=-")["totale"], sum(x["rup"] is None for x in r["contratti"]))
        self.assertGreater(self.fai("get", f"{C}?chiusi=1")["totale"], 2)
        self.fai("get", f"{C}?semaforo=blu", stato=422)
        self.fai("get", f"{C}/esporta?formato=xlsx", stato=403)
        self.fai("get", f"{C}/riunione?formato=xlsx", stato=403)
        self.fai("get", C, stato=403, c=self.entra("altro"))
        self.permessi("TECNICI", {"programmazione.cruscotto": "usa", "procedimento.riepilogo": "mostra"})
        self.assertEqual(self.fai("get", C)["contratti"][0]["percorso"], f"/vai/procedimento/riepilogo?id={self.id['uno']}")
        righe = list(load_workbook(io.BytesIO(self.fai("get", f"{C}/esporta?formato=xlsx"))).active.iter_rows(values_only=True))
        self.assertEqual((len(righe), righe[0][0]), (3, "Contratto"))
        pagina = load_workbook(io.BytesIO(self.fai("get", f"{C}/riunione?formato=xlsx"))).active
        testo = " ".join(str(v) for r in pagina.iter_rows(values_only=True) for v in r if v is not None)
        self.assertIn("Da guardare per primi", testo)
        self.assertIn("Tempi: Fine passata", testo)
        # soglie: solo l'amministratore
        nuove = {"giorni_preavviso": 30, "modifiche_giallo": 5, "modifiche_rosso": 50}
        self.fai("put", f"{C}/soglie", nuove, 403)
        capo = self.entra("capo")
        self.fai("put", f"{C}/soglie", nuove | {"modifiche_rosso": 5}, 422, capo)
        self.assertEqual({x["codice"]: x["valore"] for x in self.fai("put", f"{C}/soglie", nuove, c=capo)["soglie"]}, nuove)
        self.assertEqual(self.fai("get", C)["soglie"], nuove)


if __name__ == "__main__":
    unittest.main()
