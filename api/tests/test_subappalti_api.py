"""Subappalti via HTTP (31/12/2026), dati inventati in SQLite: registro, Excel, termini, documenti, lettere, permessi, scadenzario.

    cd api/tests && python test_subappalti_api.py
"""

from __future__ import annotations

import asyncio
import io
import unittest
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from test_affitti_api import RADICE, AffittiApi
from test_patrimonio_api import ENTE

from common.dati_ente.modelli import Contratto, Operatore
from common.modelli import leggi_modello
from common.models import ModelloAtto, TipologiaAtto
from common.subappalti import norme as N
from common.subappalti.modelli import TipoDocumento
from common.subappalti.scadenze import scadenze
from common.subappalti.segnali import segnali

P, S = "/api/v1/patrimonio/subappalti", "/api/v1/subappalti"
OGGI = date.today()


def giorni_fa(n: int) -> str:
    return (OGGI - timedelta(days=n)).isoformat()


# preparazione e aiuti dei test degli affitti, senza le loro prove
_Base = type("_Base", (AffittiApi,), {n: None for n in dir(AffittiApi) if n.startswith("test_")})


class SubappaltiApi(_Base):
    def setUp(self):
        super().setUp()
        self.permessi({"contratti": "usa"})
        self.scrivi(Contratto(id=901, codice="26L99", cig="Z99TEST001", anno=2026, categoria="L", progressivo=99, oggetto_breve="Tetto di prova", titolo="Tetto di prova",
                              importo=Decimal(3_000_000), data_avvio_procedura=date(2026, 1, 10)),
                    Operatore(id=902, denominazione="Lattonieri Prova srl", tipo="impresa", partita_iva="09876543210"),
                    *(TipoDocumento(nome=n, momento=m, per_tipo=p, obbligatorio=o, norma=x) for n, m, p, o, x in N.DOCUMENTI_INIZIALI))  # fmt: skip

    def put(self, percorso, corpo, stato=200):
        return self.ok(self.c.put(percorso, base_url=ENTE, json=corpo), stato)

    def test_percorso(self):
        r = self.post(P, {"contratto": "z99test001", "impresa": "Lattonieri Prova srl", "importo": 40000, "data_istanza": giorni_fa(5), "dimensione": N.MICRO}, 201)
        riga = r.get("riga", r)
        self.assertEqual((riga["contratto"], riga["contratto_id"], riga["impresa_cf"]), ("26L99", 901, "09876543210"))
        id_ = riga["id"]
        (i,) = self.get(f"{S}/istanze")["righe"]
        self.assertEqual((i["giorni"], i["esito"]), (10, "In corso"))
        d = self.get(f"{S}/{id_}/documenti")
        self.assertEqual(len(d["documenti"]), 9)  # senza quello dei subaffidamenti
        self.assertEqual(self.get(f"{S}/pagamenti/901")["imprese"], [])  # non ancora autorizzato
        self.put(f"{P}/{id_}", {"stato": N.AUTORIZZATO, "atto": "n. 1", "data_atto": OGGI.isoformat()})
        self.assertIn("DURC", str(self.get(f"{S}/pagamenti/901")["imprese"][0]["manca"]))
        for t in d["documenti"]:
            self.put(f"{S}/{id_}/documenti", {"tipo_id": t["tipo_id"], "ricevuto_il": giorni_fa(1), "scadenza": (OGGI + timedelta(days=20)).isoformat() if "DURC" in t["nome"] else None})
        self.assertEqual(self.get(f"{S}/pagamenti/901")["imprese"][0]["manca"], [])
        self.assertEqual(self.get(f"{S}/somme")["righe"][0]["quota"], 1.33)
        self.assertEqual({x["gravita"] for x in self.get(f"{S}/controlli")["righe"]} & {"alta"}, set())
        titoli, segni = asyncio.run(self._moduli())
        self.assertEqual(titoli, ["DURC del subappaltatore in scadenza"])
        self.assertEqual([x.livello for x in segni[901]], ["verde"])
        self.ok(self.c.delete(f"{P}/{id_}", base_url=ENTE), 409)  # ha documenti
        self.put(f"{S}/{id_}/documenti", {"tipo_id": d["documenti"][0]["tipo_id"]})  # tolto
        self.assertEqual(len(self.get(f"{S}/pagamenti/901")["imprese"][0]["manca"]), 1)

    async def _moduli(self):
        motore = create_async_engine(self.url)
        async with AsyncSession(motore) as s:
            r = [x.titolo for x in await scadenze(s, s, "x", 30)], await segnali(s, s, "x", [901, 1])
        await motore.dispose()
        return r

    def test_excel(self):
        from openpyxl import Workbook

        f = Workbook()
        f.active.append(["CIG", "Impresa", "Tipo", "Importo €", "Data dell'istanza", "Contratto"])
        f.active.append(["Z99TEST001", "Alfa Prova", "Subaffidamento comunicato", 9000, date(2026, 3, 2), None])
        f.active.append([None, "Beta Prova", "Subappalto", "120.000,50", "02/03/2026", "99X99"])
        b = io.BytesIO()
        f.save(b)
        r = self.ok(self.c.post(f"{P}/importa", base_url=ENTE, data={"file": (io.BytesIO(b.getvalue()), "sub.xlsx"), "conferma": "1"}))
        self.assertTrue(r["applicata"], r)
        righe = {x["impresa"]: x for x in self.get(P)["righe"]}
        self.assertEqual((righe["Alfa Prova"]["contratto_id"], righe["Alfa Prova"]["stato"]), (901, N.COMUNICATO))
        self.assertIsNone(righe["Beta Prova"]["contratto_id"])
        self.assertIn("Contratto non abbinato", {x["controllo"] for x in self.get(f"{S}/controlli")["righe"]})
        self.assertEqual(self.c.get(f"{S}/istanze?formato=xlsx", base_url=ENTE).status_code, 200)

    def test_lettera(self):
        r = self.post(P, {"contratto_id": 901, "impresa": "Alfa Prova", "importo": 9000, "data_istanza": giorni_fa(2)}, 201)
        id_ = r.get("riga", r)["id"]
        self.permessi({"contratti": "usa", "atti": "usa"})
        ente = self.ente()
        self.post(f"{S}/{id_}/lettera", {"modello": "SUBAPPALTI_INTEGRAZIONE"}, 409)
        m = leggi_modello((RADICE / "pacchetto/aura_subappalti/modelli/subappalti_integrazione.yaml").read_text(encoding="utf-8")).d
        self.scrivi(TipologiaAtto(codice="COMUNICAZIONE", descrizione="Lettera", ordine=1))
        self.scrivi(ModelloAtto(ente_id=ente, codice=m.codice, versione=1, titolo=m.titolo, tipologia_atto="COMUNICAZIONE", provvedimento="Lettera", sorgente="prova",
                                definizione_json=m.model_dump(mode="json"), attivo=True))  # fmt: skip
        b = self.post(f"{S}/{id_}/lettera", {"modello": m.codice}, 201)
        testo = str(self.get(f"/api/v1/bozze/{b['id']}"))
        for atteso in ("Alfa Prova", "Contratto di subappalto", "Tetto di prova"):
            self.assertIn(atteso, testo)
        self.assertEqual(self.get(P)["righe"][0]["stato"], N.DA_ISTRUIRE)  # la bozza non cambia lo stato

    def test_permessi(self):
        self.permessi({"contratti": "mostra"})
        self.get(f"{S}/istanze")
        self.get(f"{S}/istanze?formato=xlsx", 403)
        self.post(P, {"impresa": "X"}, 403)
        self.permessi({"contratti.subappalti": "inattivo"})
        self.get(f"{S}/istanze", 403)
        self.get(P, 403)


del AffittiApi, _Base

if __name__ == "__main__":
    unittest.main()
