"""Finanziamenti e Incentivi tecnici via HTTP (31/12/2026), dati inventati sul campione in SQLite: griglia, importazione del foglio con il codice o il
CIG del contratto, fonte delle fatture, rendicontazione, importazione dall'antincendio; regole di prova, fondo, gruppo di lavoro, attestazione,
prospetto in Excel e Word, limite annuo, permessi.

    cd api/tests && python test_finanziamenti_incentivi_api.py
"""

from __future__ import annotations

import asyncio
import io
import sys
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "api" / "src"), str(RADICE / "api" / "tests")]

from openpyxl import Workbook, load_workbook  # noqa: E402
from sqlalchemy import select, update  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402
from test_patrimonio_api import ENTE, PASSWORD, prepara_db  # noqa: E402

from common.config import Settings  # noqa: E402
from common.contabilita.modelli import Fattura, PagamentoFattura, QuotaFattura  # noqa: E402
from common.dati_ente.modelli import Contratto  # noqa: E402
from common.finanziamenti import scadenze as FS  # noqa: E402
from common.models import Ente, GruppoVoce, User  # noqa: E402
from common.patrimonio import fogli  # noqa: E402
from common.prevenzione_incendi.strategia import Finanziamento as FinPI  # noqa: E402
from common.prevenzione_incendi.strategia import InterventoPI, Struttura  # noqa: E402

P, F, I = "/api/v1/patrimonio", "/api/v1/finanziamenti", "/api/v1/incentivi"  # noqa: E741
OGGI = date.today()


class DocumentiFinti:
    async def converti(self, contenuto, nome, formato):
        self.html = contenuto.decode()
        return b"DOC " + formato.encode()

    async def close(self):
        pass


class Prova(unittest.TestCase):
    def setUp(self):
        from main import create_app

        self.cartella = tempfile.TemporaryDirectory()
        self.addCleanup(self.cartella.cleanup)
        self.url = f"sqlite+aiosqlite:///{self.cartella.name}/prova.db"
        prepara_db(self.url)
        self.permessi({"programmazione": "usa", "contabilita": "usa", "prevenzione_incendi": "usa"})
        self.db(self._contratto)
        app = create_app(Settings(_env_file=None, database_url=self.url, jwt_secret="x" * 40, cookie_secure=False, ente_dati="ausl", llm_provider="ollama",
                                  llm_model="prova", archivio_dir=self.cartella.name, upload_max_mb=5))  # fmt: skip
        app.state.documenti = self.documenti = DocumentiFinti()
        self.c = app.test_client()
        self.ok(self.c.post("/api/v1/auth/login", base_url=ENTE, json={"username": "tecnico", "password": PASSWORD}))

    async def _contratto(self, s):
        await s.execute(update(Contratto).where(Contratto.id == 1).values(
            importo=100_000, importo_base=480_000, importo_sicurezza=20_000, iva_percentuale=22, natura="lavori", incentivi="si", importo_incentivi=9000,
            data_avvio_procedura=date(2025, 1, 15), dec_nome="Dario Esempio", dec_email="dario@ente.example.it", finanziamento="stato"))  # fmt: skip

    def db(self, fai):
        async def giro():
            motore = create_async_engine(self.url)
            async with AsyncSession(motore) as s:
                r = await fai(s)
                await s.commit()
            await motore.dispose()
            return r

        return asyncio.run(giro())

    def permessi(self, voci: dict[str, str]) -> None:
        async def scrivi(db):
            from aiuti_gruppi import abilita_tecnici

            from common import gruppi as G

            await abilita_tecnici(db, tuple(voci))
            for voce, p in voci.items():
                for gv in (await db.scalars(select(GruppoVoce).where(GruppoVoce.voce.in_(G.foglie_di(voce))))).all():
                    gv.permesso = p

        self.db(scrivi)

    def ok(self, r, stato=200):
        self.assertEqual(r.status_code, stato, r.get_data(as_text=True)[:600])
        return r.get_json(silent=True)

    def get(self, percorso, stato=200):
        return self.ok(self.c.get(percorso, base_url=ENTE), stato)

    def post(self, percorso, corpo=None, stato=200):
        return self.ok(self.c.post(percorso, base_url=ENTE, json=corpo or {}), stato)

    def nuova(self, tabella, stato=201, **campi):
        r = self.post(f"{P}/{tabella}", campi, stato)
        return (r.get("riga") or r).get("id") if stato == 201 else r

    def carica(self, tabella, titoli, *righe):
        wb = Workbook()
        for r in (titoli, *righe):
            wb.active.append(r)
        b = io.BytesIO()
        wb.save(b)
        return self.ok(self.c.post(f"{P}/{tabella}/importa", base_url=ENTE, data={"file": (io.BytesIO(b.getvalue()), "x.xlsx"), "conferma": "1"}))


class FinanziamentiApi(Prova):
    async def _fatture(self, s):
        ente = await s.scalar(select(Ente.id).where(Ente.codice == "ausl"))
        for n, stato in ((1, "liquidata"), (2, "pagata"), (3, "ricevuta")):
            s.add(Fattura(id=f"f{n}", ente_id=ente, chiave=f"k{n}", numero=str(n), data=date(2026, 5, n), fornitore="Impresa Prova", imponibile=D(10_000), iva=D(2200),
                          totale=D(12_200), netto_a_pagare=D(10_000), stato=stato))  # fmt: skip
            s.add(QuotaFattura(fattura_id=f"f{n}", contratto_id=1, imponibile=D(10_000), iva=D(2200)))
        s.add(PagamentoFattura(fattura_id="f2", data=OGGI, importo=D(10_000), riferimento="M77"))

    def test_flusso(self):
        self.db(self._fatture)
        self.assertIn("Contratto senza riparto", {r["controllo"] for r in self.get(f"{F}/avvisi")["righe"]})
        r = self.carica("finanziamenti", ["Finanziamento", "Fonte", "Importo assegnato €", "Responsabile (e-mail)"], ["Fondo A", "Stato", 90000, "resp@ente.example.it"], ["Fondo B", "Regione", 50000, None])
        self.assertTrue(r["applicata"], r)
        # il contratto per codice, il finanziamento per nome; poi per CIG
        r = self.carica("finanziamenti_riparto", ["Finanziamento", "Contratto", "Quota €"], ["Fondo A", "25L07", 100000])
        self.assertTrue(r["applicata"], r)
        q = self.get(f"{F}/quadro")["righe"]
        a = next(x for x in q if x["finanziamento"] == "Fondo A")
        self.assertEqual((a["ripartito"], a["impegnato"], a["liquidato"], a["pagato"], a["residuo"]), (100000, 100000, 24400, 12200, -10000))
        self.assertIn("Riparto oltre l'assegnato", {r["controllo"] for r in self.get(f"{F}/avvisi")["righe"]})
        self.assertTrue(self.carica("finanziamenti_riparto", ["Finanziamento", "CIG", "Quota €"], ["Fondo B", "B123456789", 20000])["applicata"])
        self.nuova("finanziamenti_riparto", 409, finanziamento_id=a["id"], contratto_id=1)
        senza = self.get(f"{F}/fatture?quali=senza_fonte")["righe"]
        self.assertEqual(len(senza), 3)
        self.post(f"{F}/fatture/fonte", {"finanziamento_id": a["id"], "fatture": [["f1", 1], ["f2", 1]]})
        self.post(f"{F}/fatture/fonte", {"finanziamento_id": 999, "fatture": [["f3", 1]]}, 422)
        self.assertEqual(len(self.get(f"{F}/fatture?quali=senza_fonte")["righe"]), 1)
        r = self.get(f"{F}/rendicontazione?finanziamento={a['id']}")
        self.assertTrue(any(x["documento"] == "Pagamento" and x["estremi"] == "mandato M77" for x in r["righe"]))
        self.assertGreater(r["manca"], 0)
        self.get(f"{F}/rendicontazione", 422)
        self.get(f"{F}/rendicontazione?finanziamento=999", 404)
        f = self.c.get(f"{F}/rendicontazione?finanziamento={a['id']}&formato=xlsx", base_url=ENTE)
        self.assertEqual([c.value for c in load_workbook(io.BytesIO(f.data)).active[1]][:3], ["Contratto", "Documento", "Estremi"])
        self.ok(self.c.delete(f"{P}/finanziamenti/{a['id']}", base_url=ENTE), 409)  # ha dei contratti
        # scadenze per lo scadenzario
        self.nuova("finanziamenti_scadenze", finanziamento_id=a["id"], tipo="Rendicontazione", data=(OGGI + timedelta(20)).isoformat())
        s = self.db(lambda s: FS.scadenze(s, s, "", 90))
        self.assertEqual([(x.voce, x.oggetto, x.responsabile, x.peso) for x in s], [("programmazione.finanziamenti", "Fondo A", "resp@ente.example.it", "alto")])
        self.assertEqual(self.db(lambda s: FS.scadenze(s, s, "", 10)), [])

    def test_antincendio(self):
        async def dati(s):
            s.add(FinPI(id=5, nome="Piano antincendio", fonte="Regione", importo=D(70_000), stato="Assegnato"))
            s.add(Struttura(id=1, sede_id=9, denominazione="Struttura prova", tipologia="Ospedale oltre 25 posti letto", stato="Da adeguare"))
            await s.flush()
            s.add(InterventoPI(struttura_id=1, descrizione="Porte", importo=D(30_000), finanziamento_id=5, contratto_id=1))

        self.db(dati)
        self.assertEqual([r["contratti"] for r in self.get(f"{F}/antincendio")["righe"]], [1])
        self.assertEqual(self.post(f"{F}/antincendio", {"ids": [5]}), {"finanziamenti": 1, "contratti": 1})
        self.assertEqual(self.get(f"{F}/antincendio")["righe"], [])
        self.post(f"{F}/antincendio", {"ids": [5]}, 409)
        self.assertEqual(self.get(f"{F}/quadro")["righe"][0]["ripartito"], 30000)

    def test_permessi(self):
        self.permessi({"programmazione": "mostra"})
        self.get(f"{F}/quadro")
        self.get(f"{F}/quadro?formato=xlsx", 403)
        self.post(f"{F}/fatture/fonte", {"finanziamento_id": 1, "fatture": [["f1", 1]]}, 403)
        self.permessi({"programmazione": "inattivo"})
        self.get(f"{F}/quadro", 403)
        self.get(f"{P}/finanziamenti", 403)


class IncentiviApi(Prova):
    def test_flusso(self):
        self.assertTrue(self.get(f"{I}/regole")["vuote"])
        self.post(f"{I}/regole/prova", stato=201)
        self.post(f"{I}/regole/prova", stato=409)
        self.assertEqual({r["quote"] for r in self.get(f"{I}/regole")["righe"]}, {100})
        self.assertEqual([r["id"] for r in self.get(f"{I}/contratti")["righe"]], [1])
        self.assertEqual(self.post(f"{I}/contratti", {"contratti": [1]}), {"creati": 1})
        self.post(f"{I}/contratti", {"contratti": [1]}, 409)
        r = self.get(f"{I}/fondi")
        f = r["righe"][0]
        self.assertEqual((f["base"], f["fondo"], f["personale"], f["innovazione"], f["stanziato"]), (500000, 10000, 8000, 2000, 9000))
        self.assertIn("supera di 1.000,00", f["note"])
        self.assertIn("da sostituire", r["messaggio"])
        # gruppo: RUP dal contratto; il DL del campione è un professionista esterno e non si propone
        p = self.get(f"{I}/proposte")["righe"]
        self.assertEqual([x["funzione"] for x in p], ["Responsabile unico del progetto"])
        scelta = [{"fondo_id": f["id"], "funzione": p[0]["funzione"]}]
        self.post(f"{I}/proposte", {"proposte": scelta}, 422)  # senza la dichiarazione
        self.assertEqual(self.post(f"{I}/proposte", {"proposte": scelta, "dichiara_dipendenti": True}), {"creati": 1})
        a = self.get(f"{I}/attivita")["righe"][0]
        self.assertEqual((a["quota"], a["stato"]), (2400, "da attestare"))  # 30% di 8.000
        ieri = (OGGI - timedelta(1)).isoformat()
        corpo = {"incarichi": [a["id"]], "svolta": 50, "svolta_al": ieri, "dichiara_svolta": True}
        self.post(f"{I}/attivita/attesta", {**corpo, "dichiara_svolta": False}, 422)
        self.post(f"{I}/attivita/attesta", {**corpo, "svolta_al": (OGGI + timedelta(1)).isoformat()}, 422)
        self.post(f"{I}/attivita/attesta", corpo)
        self.post(f"{I}/attivita/annulla", {"incarichi": [a["id"]]})
        self.post(f"{I}/attivita/attesta", {**corpo, "svolta": 100})
        self.ok(self.c.patch(f"{P}/incentivi_incarichi/{a['id']}", base_url=ENTE, json={"parte": 10}), 409)
        # limite annuo: prima oltre, poi verificato dal personale
        anno = (OGGI - timedelta(1)).year
        lim = self.nuova("incentivi_limiti", persona_id=a["persona_id"], anno=anno, importo=1000)
        self.assertFalse(self.get(f"{I}/liquidabili")["righe"][0]["pronta"])
        self.post(f"{I}/prospetti", {"incarichi": [a["id"]]}, 409)
        self.ok(self.c.patch(f"{P}/incentivi_limiti/{lim}", base_url=ENTE, json={"importo": None, "dichiara_verificato": True}))
        n = self.post(f"{I}/prospetti", {"incarichi": [a["id"]]}, 201)["prospetto"]
        self.assertEqual(n, f"{OGGI.year}/1")
        self.post(f"{I}/prospetti", {"incarichi": [a["id"]]}, 409)
        self.post(f"{I}/attivita/annulla", {"incarichi": [a["id"]]}, 409)
        x = self.get(f"{I}/prospetti")["righe"][0]
        self.assertAlmostEqual(x["costo"], 2400, delta=0.05)
        def foglio(formato):
            avviso, righe = fogli.leggi(self.c.get(f"{I}/prospetti/{n}?formato={formato}", base_url=ENTE).data, f"x.{formato}")
            return avviso[0], [r[0] for r in righe]

        for formato in ("xlsx", "ods", "csv"):  # finché le regole sono di prova l'avviso è in testa
            avviso, prima = foglio(formato)
            self.assertIn("da sostituire con il regolamento", avviso, formato)
            self.assertEqual(prima, ["Persona", "Paolo Bianco", "Totale"], formato)
        self.assertEqual(self.c.get(f"{I}/prospetti/{n}?formato=docx", base_url=ENTE).data, b"DOC docx")
        self.assertIn("Paolo Bianco", self.documenti.html)
        self.assertIn("Non usare questo prospetto per pagare", self.documenti.html)
        self.get(f"{I}/prospetti/2020/9", 404)
        riga = self.get(f"{P}/incentivi_liquidazioni")["righe"][0]
        self.ok(self.c.patch(f"{P}/incentivi_liquidazioni/{riga['id']}", base_url=ENTE, json={"lordo": 1}), 409)
        self.ok(self.c.patch(f"{P}/incentivi_liquidazioni/{riga['id']}", base_url=ENTE, json={"data_liquidazione": OGGI.isoformat(), "atto": "Det. 1"}))
        q = self.get(f"{I}/persone?anno={anno}")["righe"][0]
        self.assertEqual((q["maturato"], q["liquidato"], q["esito"]), (x["lordo"], x["lordo"], "entro il limite"))
        self.assertEqual(self.get(f"{I}/fondi")["righe"][0]["liquidato"], 2400)
        # L. 242/2026, comma 338: cambiando l'IRAP le quote liquidate restano com'erano e non nascono avvisi di recupero
        reg = self.get(f"{P}/incentivi_regolamenti")["righe"][0]["id"]
        prima = (self.get(f"{I}/prospetti")["righe"], self.get(f"{I}/persone?anno={anno}")["righe"], self.get(f"{I}/fondi")["righe"], self.get(f"{I}/liquidabili")["righe"])
        self.ok(self.c.patch(f"{P}/incentivi_regolamenti/{reg}", base_url=ENTE, json={"irap": 0, "provvisorio": False, "nome": "Regolamento"}))
        dopo = (self.get(f"{I}/prospetti")["righe"], self.get(f"{I}/persone?anno={anno}")["righe"], self.get(f"{I}/fondi")["righe"], self.get(f"{I}/liquidabili")["righe"])
        for x in (*prima[2], *dopo[2]):
            x.pop("note")  # cambia solo «valori di prova»
        self.assertEqual(prima, dopo)
        for formato in ("xlsx", "ods", "csv"):  # con il regolamento vero niente avviso
            self.assertEqual(foglio(formato), ("Persona", ["Paolo Bianco", "Totale"]), formato)

    def test_regole_delle_righe(self):
        self.post(f"{I}/regole/prova", stato=201)
        reg = self.get(f"{P}/incentivi_regolamenti")["righe"][0]["id"]
        self.nuova("incentivi_aliquote", 409, regolamento_id=reg, settore="Lavori", oltre=0, aliquota=2.5)
        self.nuova("incentivi_aliquote", 409, regolamento_id=reg, settore="Lavori", oltre=500000, fino=600000, aliquota=1)
        self.nuova("incentivi_funzioni", 409, regolamento_id=reg, settore="Lavori", funzione="Verifica di conformità", quota=5)
        self.nuova("incentivi_regolamenti", 409, nome="Altro", dal="2025-01-01", oneri=20, irap=8.5)
        fondo = self.nuova("incentivi_fondi", contratto_id=1, settore="Servizi e forniture")
        self.assertIn("direttore dell'esecuzione", self.get(f"{I}/fondi")["righe"][0]["note"])
        esterno = self.nuova("incentivi_persone", nome="Esterna Prova", dipendente=False)
        self.nuova("incentivi_incarichi", 409, fondo_id=fondo, persona_id=esterno, funzione="Direzione dei lavori")

    def test_nessuno_attesta_la_propria(self):
        async def mail(s):
            await s.execute(update(User).where(User.username == "tecnico").values(email="paolo.bianco@ausl.example.it"))

        self.post(f"{I}/regole/prova", stato=201)
        self.post(f"{I}/contratti", {"contratti": [1]})
        p = self.get(f"{I}/proposte")["righe"][0]
        self.post(f"{I}/proposte", {"proposte": [{"fondo_id": p["fondo_id"], "funzione": p["funzione"]}], "dichiara_dipendenti": True})
        self.db(mail)
        a = self.get(f"{I}/attivita")["righe"][0]
        self.post(f"{I}/attivita/attesta", {"incarichi": [a["id"]], "svolta": 100, "svolta_al": OGGI.isoformat(), "dichiara_svolta": True}, 409)

    def test_permessi(self):
        self.permessi({"contabilita": "mostra"})
        self.get(f"{I}/persone")
        self.get(f"{I}/persone?formato=xlsx", 403)
        self.get(f"{I}/prospetti/2026/1", 403)
        self.post(f"{I}/regole/prova", stato=403)
        self.permessi({"contabilita": "usa", "contabilita.incentivi": "inattivo"})
        for r in ("fondi", "attivita", "persone", "liquidabili", "prospetti", "proposte", "regole", "contratti"):
            self.get(f"{I}/{r}", 403)
        for t in ("incentivi_persone", "incentivi_incarichi", "incentivi_limiti", "incentivi_liquidazioni", "incentivi_fondi"):
            self.get(f"{P}/{t}", 403)
            self.get(f"{P}/{t}/voci", 403)


if __name__ == "__main__":
    unittest.main()
