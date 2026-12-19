"""«Popola da banche dati» nel worker (worker/src/archivi.py, lavoro POPOLA_SCARICA) con fonti finte
(httpx.MockTransport, file piccoli): elenco dei comuni ISTAT (xlsx) salvato per codice ISTAT;
particelle di Zornade via MCP (chiave decifrata e inviata nell'intestazione, comune omonimo
scartato); CIG e aggiudicatari ANAC (CKAN, ZIP mensili, filtro per stazione appaltante e anno,
aggiornamenti senza doppioni) salvati come contratti e operatori; lettori di common/archivi.
    cd worker/tests && python test_popola_worker.py
"""

from __future__ import annotations

import asyncio
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(RADICE), str(RADICE / "worker" / "src")]

import httpx  # noqa: E402
from openpyxl import Workbook  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from archivi import LavoriArchivi  # noqa: E402
from common import rete  # noqa: E402
from common.archivi import anac, istat, zornade  # noqa: E402
from common.archivi.modelli import DatoPopola, LavoroArchivi, ServerMcp  # noqa: E402
from common.cifratura import cifra  # noqa: E402
from common.models import Base, Ente  # noqa: E402

CHIAVE = "chiave-di-prova-dei-segreti"
INTESTAZIONE_ISTAT = ["Codice Regione", "Codice dell'Unità territoriale sovracomunale \n(valida a fini statistici)",
                      "Codice Provincia (Storico)(1)", "Progressivo del Comune (2)", "Codice Comune formato alfanumerico",
                      "Denominazione (Italiana e straniera)", "Denominazione in italiano", "Denominazione altra lingua",
                      "Codice Ripartizione Geografica", "Ripartizione geografica", "Denominazione Regione",
                      "Denominazione dell'Unità territoriale sovracomunale \n(valida a fini statistici)",
                      "Tipologia di Unità territoriale sovracomunale ", "Flag Comune capoluogo", "Sigla automobilistica",
                      "Codice Comune formato numerico", "Codice Catastale del Comune"]  # fmt: skip


def xlsx_istat() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(INTESTAZIONE_ISTAT)
    ws.append(["08", "039", "039", "014", "039014", "Ravenna", "Ravenna", None, 2, "Nord-est", "Emilia-Romagna", "Ravenna",
               2, 1, "RA", 39014, "H199"])
    ws.append(["08", "040", "040", "007", "040007", "Cesena", "Cesena", None, 2, "Nord-est", "Emilia-Romagna",
               "Forlì-Cesena", 2, 0, "FC", 40007, "C573"])
    ws.append(["01", "201", "001", "001", "001001", "Agliè", "Agliè", None, 1, "Nord-ovest", "Piemonte", "Torino",
               3, 0, "TO", 1001, "A074"])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


CIG_CSV = ("cig;numero_gara;oggetto_gara;importo_complessivo_gara;oggetto_lotto;importo_lotto;oggetto_principale_contratto;"
           "stato;cf_amministrazione_appaltante;denominazione_amministrazione_appaltante;anno_pubblicazione;"
           "data_pubblicazione;tipo_scelta_contraente;cod_cpv;descrizione_cpv;flag_prevalente\n"
           "B111111111;1;Gara caldaie;50000.00;Caldaia Riccione;40000.00;LAVORI;ATTIVO;02483810392;AUSL ROMAGNA;2025;"
           "2025-01-15;PROCEDURA APERTA;45331100-7;Caldaie;0\n"
           "B111111111;1;Gara caldaie;50000.00;Caldaia Riccione;40000.00;LAVORI;ATTIVO;02483810392;AUSL ROMAGNA;2025;"
           "2025-01-15;PROCEDURA APERTA;45000000-7;Lavori;1\n"
           "C222222222;2;Altro ente;1000;Altro;1000;SERVIZI;ATTIVO;00000000000;ALTRO ENTE;2025;2025-01-20;;;;1\n"
           "D333333333;3;Pulizie;9000,50;Pulizie;9000,50;SERVIZI;ATTIVO;2483810392;AUSL ROMAGNA;2025;2025-01-30;"
           "AFFIDAMENTO DIRETTO;;;1\n")  # fmt: skip
AGG_CSV = ("cig;ruolo;codice_fiscale;denominazione;tipo_soggetto;id_aggiudicazione\n"
           "B111111111;MANDATARIA;01234567890;EDIL SRL;IMPRESA;1\n"
           "B111111111;MANDANTE;IT09876543210;IMPIANTI SPA;IMPRESA;1\n"
           "C222222222;;11111111111;NON MIO;IMPRESA;2\n")  # fmt: skip
AGG_AGGIORNAMENTO = ("cig;ruolo;codice_fiscale;denominazione;tipo_soggetto;id_aggiudicazione\n"
                     "B111111111;MANDATARIA;01234567890;EDIL SRL;IMPRESA;1\n"
                     "D333333333;;RSSMRA70A01H199Z;MARIO ROSSI;;3\n")  # fmt: skip


def zip_di(nome: str, testo: str) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(nome, testo.encode("utf-8"))
    return b.getvalue()


B = anac.BASE + "/download/dataset"


def sito_anac(req: httpx.Request) -> httpx.Response:
    u = str(req.url)
    if "package_show" in u:
        if req.url.params["id"] == "cig-2025":
            ris = [{"name": "cig_csv_2025_01", "url": f"{B}/cig-2025/filesystem/cig_csv_2025_01.zip"},
                   {"name": "cig_csv_2025_02", "url": f"{B}/cig-2025/filesystem/cig_csv_2025_02.zip"},
                   {"name": "cig_json_2025_01", "url": f"{B}/cig-2025/filesystem/cig_json_2025_01.zip"}]
        else:
            ris = [{"name": "aggiudicatari_csv", "url": f"{B}/aggiudicatari/filesystem/aggiudicatari_csv.zip"},
                   {"name": "20250401-aggiudicatari_csv", "url": f"{B}/aggiudicatari/filesystem/20250401-aggiudicatari_csv.zip"},
                   {"name": "20240401-aggiudicatari_csv", "url": f"{B}/aggiudicatari/filesystem/20240401-aggiudicatari_csv.zip"}]
        return httpx.Response(200, json={"success": True, "result": {"resources": ris}})
    if u.endswith("cig_csv_2025_01.zip"):
        return httpx.Response(200, content=zip_di("cig_csv_2025_01.csv", CIG_CSV))
    if u.endswith("/aggiudicatari_csv.zip"):
        return httpx.Response(200, content=zip_di("aggiudicatari.csv", AGG_CSV))
    if u.endswith("20250401-aggiudicatari_csv.zip"):
        return httpx.Response(200, content=zip_di("agg.csv", AGG_AGGIORNAMENTO))
    if u.endswith("20240401-aggiudicatari_csv.zip"):
        raise AssertionError("aggiornamento di un anno precedente: non serve")
    return httpx.Response(404)


class PopolaWorker(unittest.TestCase):
    def setUp(self):
        # siti finti (MockTransport): considerati pubblici dalla protezione SSRF (common/rete.py)
        finto = mock.patch.object(rete, "_host_pubblico", return_value=True)
        finto.start()
        self.addCleanup(finto.stop)
        self.cartella = tempfile.TemporaryDirectory()
        self.motore = create_async_engine(f"sqlite+aiosqlite:///{self.cartella.name}/p.db", poolclass=NullPool)
        self.sm = async_sessionmaker(self.motore, expire_on_commit=False)

        async def prepara():
            async with self.motore.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            async with self.sm() as db:
                ente = Ente(codice="ausl", nome="AUSL", dati_json={}, moduli_json=[])
                db.add(ente)
                db.add(ServerMcp(codice="zornade", nome="Zornade", url="https://mcp.zornade.com/mcp",
                                 intestazione="x-api-key", segreto_cifrato=cifra("zrn_prova", CHIAVE)))
                await db.flush()
                self.ente_id = ente.id
                await db.commit()

        asyncio.run(prepara())

    def tearDown(self):
        asyncio.run(self.motore.dispose())
        self.cartella.cleanup()

    def _esegui(self, richiesta: dict, gestore) -> tuple[LavoroArchivi, list[DatoPopola]]:
        async def f():
            async with self.sm() as db:
                lavoro = LavoroArchivi(ente_id=self.ente_id, tipo="POPOLA_SCARICA", stato="IN_CODA", richiesta=richiesta)
                db.add(lavoro)
                await db.commit()
            http = httpx.AsyncClient(transport=httpx.MockTransport(gestore))
            lavori = LavoriArchivi(self.sm, http=http, chiave_cifratura=CHIAVE)
            await lavori.gestisci({"lavoro_id": lavoro.id})
            await lavori.attendi_tutti()
            await http.aclose()
            async with self.sm() as db:
                return await db.get(LavoroArchivi, lavoro.id), list((await db.scalars(
                    select(DatoPopola).order_by(DatoPopola.tipologia, DatoPopola.chiave))).all())  # fmt: skip

        return asyncio.run(f())

    def test_comuni_istat(self):
        visti = []

        def sito(req):
            visti.append(str(req.url))
            return httpx.Response(200, content=xlsx_istat())

        lavoro, righe = self._esegui({"tipologia": "COMUNI"}, sito)
        self.assertEqual(lavoro.stato, "COMPLETATA", lavoro.risultato)
        self.assertEqual(visti, [istat.URL_ISTAT])
        self.assertEqual([r.chiave for r in righe], ["001001", "039014", "040007"])
        self.assertEqual(righe[2].dati["provincia"], "FC")
        self.assertEqual(righe[2].dati["provincia_nome"], "Forlì-Cesena")
        self.assertIn("3 comuni di 2 regioni", lavoro.risultato["messaggio"])
        # di nuovo: sostituisce, non duplica
        lavoro, righe = self._esegui({"tipologia": "COMUNI"}, sito)
        self.assertEqual(len(righe), 3)
        regioni = istat.regioni_province([r.dati for r in righe])
        self.assertEqual([(x["regione"], [p["sigla"] for p in x["province"]]) for x in regioni],
                         [("Piemonte", ["TO"]), ("Emilia-Romagna", ["FC", "RA"])])  # fmt: skip

    def test_istat_reindirizzamento_interno(self):
        """Indirizzo dell'elenco cambiato dall'utente: il reindirizzamento verso un indirizzo
        interno (metadata del cloud) è bloccato prima di contattarlo."""
        visti = []

        def sito(req):
            visti.append(str(req.url))
            return httpx.Response(301, headers={"Location": "http://169.254.169.254/latest/meta-data"})

        with mock.patch.object(rete, "_host_pubblico", side_effect=lambda h, p: h == "www.istat.it"):
            lavoro, righe = self._esegui({"tipologia": "COMUNI", "url": "https://www.istat.it/elenco.xlsx"}, sito)
        self.assertEqual(lavoro.stato, "ERRORE")
        self.assertIn("169.254.169.254", lavoro.errore)
        self.assertEqual(visti, ["https://www.istat.it/elenco.xlsx"])
        self.assertEqual(righe, [])

    def test_istat_file_non_valido(self):
        lavoro, righe = self._esegui({"tipologia": "COMUNI"}, lambda r: httpx.Response(200, content=b"a;b\n1;2\n"))
        self.assertEqual(lavoro.stato, "ERRORE")
        self.assertIn("elenco dei comuni", lavoro.errore)
        self.assertEqual(righe, [])

    def test_catasto_zornade(self):
        chiamate = []

        def mcp(req):
            m = json.loads(req.content) if req.content else {}
            chiamate.append((req.headers.get("x-api-key"), m))
            if m.get("method") == "initialize":
                return httpx.Response(400, json={"jsonrpc": "2.0", "id": m["id"], "error": {"message": "usa server/discover"}})
            if m.get("method") == "tools/call":
                foglio = m["params"]["arguments"]["foglio"]
                corpo = {"data": [
                    {"fid": 10, "municipality": {"name": "Ravenna", "code": "H199"}, "foglio": foglio, "label": "1450",
                     "area_m2": 812.3, "centroid": {"lat": 44.4, "lng": 12.2}},
                    {"fid": 11, "municipality": {"name": "Ravenna", "code": "H199"}, "foglio": foglio, "label": "1451"},
                    {"fid": 12, "municipality": {"name": "Ravenna di Sopra"}, "foglio": foglio, "label": "7"},
                ], "meta": {"licenses": ["Agenzia delle Entrate"], "zornade_attribution_required": True}}
                return httpx.Response(200, json={"jsonrpc": "2.0", "id": m["id"], "result": {
                    "content": [{"type": "text", "text": json.dumps(corpo)}], "isError": False}})
            return httpx.Response(202)

        lavoro, righe = self._esegui({"tipologia": "CATASTO", "comune_id": 51, "comune": "Ravenna", "foglio": "120, 121"}, mcp)
        self.assertEqual(lavoro.stato, "COMPLETATA", lavoro.risultato)
        self.assertEqual([r.chiave for r in righe], ["51|120|1450|", "51|120|1451|", "51|121|1450|", "51|121|1451|"])
        self.assertEqual(righe[0].dati["area_m2"], 812.3)
        self.assertEqual(righe[0].dati["lon"], 12.2)
        self.assertTrue(all(k == "zrn_prova" for k, _ in chiamate))
        argomenti = [m["params"]["arguments"] for _, m in chiamate if m.get("method") == "tools/call"]
        self.assertEqual(argomenti[0], {"comune": "Ravenna", "foglio": "120", "limit": 100})

    def test_catasto_errore_strumento(self):
        def mcp(req):
            m = json.loads(req.content)
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": m.get("id"), "result": {
                "content": [{"type": "text", "text": "ERROR (HTTP 429): troppe richieste"}], "isError": True}})

        lavoro, _ = self._esegui({"tipologia": "CATASTO", "comune_id": 51, "comune": "Ravenna", "foglio": "1"}, mcp)
        self.assertEqual(lavoro.stato, "ERRORE")
        self.assertIn("429", lavoro.errore)

    def test_anac_contratti_e_operatori(self):
        lavoro, righe = self._esegui({"tipologia": "ANAC", "anno": 2025, "codice_fiscale": "02483810392"}, sito_anac)
        self.assertEqual(lavoro.stato, "COMPLETATA", lavoro.risultato)
        contratti = {r.chiave: r.dati for r in righe if r.tipologia == "CONTRATTI"}
        operatori = {r.chiave: r.dati for r in righe if r.tipologia == "OPERATORI"}
        self.assertEqual(sorted(contratti), ["B111111111", "D333333333"])  # non quello dell'altro ente
        b = contratti["B111111111"]
        self.assertEqual((b["oggetto"], b["importo"], b["cpv"], b["oggetto_principale"]), ("Caldaia Riccione", 40000.0, "45000000-7", "LAVORI"))
        self.assertEqual([a["codice_fiscale"] for a in b["aggiudicatari"]], ["01234567890", "09876543210"])  # senza doppioni
        self.assertEqual(contratti["D333333333"]["importo"], 9000.5)
        self.assertEqual(sorted(operatori), ["01234567890", "09876543210", "RSSMRA70A01H199Z"])
        self.assertEqual(operatori["RSSMRA70A01H199Z"]["tipo"], "professionista")
        self.assertIsNone(operatori["RSSMRA70A01H199Z"]["partita_iva"])
        self.assertEqual(operatori["09876543210"]["partita_iva"], "09876543210")
        self.assertIn("2 CIG del 2025", lavoro.risultato["messaggio"])

    def test_anac_senza_file(self):
        lavoro, _ = self._esegui({"tipologia": "ANAC", "anno": 2031, "codice_fiscale": "02483810392"},
                                 lambda r: httpx.Response(404))
        self.assertEqual(lavoro.stato, "ERRORE")
        self.assertIn("Nessun file dei CIG", lavoro.errore)
        lavoro, _ = self._esegui({"tipologia": "ANAC", "anno": 2031}, lambda r: httpx.Response(404))
        self.assertIn("Codice fiscale dell'ente non indicato", lavoro.errore)

    def test_norma_cf_e_zornade(self):
        self.assertEqual(anac.norma_cf(" it 01234567890 "), "01234567890")
        self.assertEqual(anac.norma_cf("2483810392"), "02483810392")
        self.assertEqual(anac.norma_cf("rssmra70a01h199z"), "RSSMRA70A01H199Z")
        elenco, meta = zornade.particelle(json.dumps({"data": {"parcels": [{"sheet": "007", "parcel": "12"}]}, "meta": {"x": 1}}))
        self.assertEqual((elenco[0]["foglio"], elenco[0]["particella"], meta), ("7", "12", {"x": 1}))
        self.assertEqual(zornade.intestazioni("Authorization", cifra("k", CHIAVE), CHIAVE), {"Authorization": "Bearer k"})


if __name__ == "__main__":
    unittest.main()
