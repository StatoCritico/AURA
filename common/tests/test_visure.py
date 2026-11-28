"""Client del servizio visure (common/visure.py) contro un visura-api finto: chiave nell'intestazione
X-API-Key, Terreni e Fabbricati accodati insieme, attesa fino alla conclusione, errori (coda
piena, chiave errata, visura fallita, tempo scaduto), controlli sul subalterno.
    python -m unittest common.tests.test_visure
"""

from __future__ import annotations

import asyncio
import json
import unittest

import httpx

from common.visure import (
    CodaPiena,
    Particella,
    TempoScaduto,
    VisuraFallita,
    VisureClient,
    VisureError,
)

P = Particella(provincia="Forli'-Cesena", comune="CESENA", foglio="100", particella="50", codice_belfiore="c573")


class ServizioFinto:
    def __init__(self, chiave="segreta", stati=None, codice_post=200):
        self.chiave = chiave
        self.stati = stati or {}  # request_id -> lista di risposte di GET /visura/{id}
        self.codice_post = codice_post
        self.ricevute: list[tuple[str, str, dict | None]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        corpo = json.loads(req.content) if req.content else None
        self.ricevute.append((req.method, req.url.path, corpo))
        if req.url.path == "/health":
            return httpx.Response(200, json={"status": "healthy", "authenticated": True, "queue_size": 2})
        if req.headers.get("X-API-Key") != self.chiave:
            return httpx.Response(403, json={"detail": "API Key non valida o mancante"})
        if req.method == "POST" and req.url.path == "/visura":
            if self.codice_post != 200:
                return httpx.Response(self.codice_post, json={"detail": "Coda piena (200)"})
            tipi = [corpo["tipo_catasto"]] if corpo.get("tipo_catasto") else ["T", "F"]
            return httpx.Response(200, json={"request_ids": [f"req_{t}_1" for t in tipi], "tipos_catasto": tipi,
                                             "status": "queued"})
        if req.method == "POST" and req.url.path == "/visura/intestati":
            return httpx.Response(200, json={"request_id": "intestati_F_3_1", "status": "queued", "queue_position": 1})
        if req.method == "GET" and req.url.path.startswith("/visura/"):
            rid = req.url.path.rsplit("/", 1)[1]
            coda = self.stati.get(rid) or [{"request_id": rid, "status": "processing"}]
            return httpx.Response(200, json=coda.pop(0) if len(coda) > 1 else coda[0])
        return httpx.Response(404, json={"detail": "Not Found"})


def completata(rid, tipo, dati):
    return {"request_id": rid, "tipo_catasto": tipo, "status": "completed", "data": dati, "error": None,
            "timestamp": "2026-11-28T10:00:00"}


def client(servizio, chiave="segreta"):
    return VisureClient("http://visura:8000/", chiave, http=httpx.AsyncClient(transport=httpx.MockTransport(servizio)))


class Visure(unittest.TestCase):
    def test_stato_senza_chiave(self):
        async def prova():
            async with client(ServizioFinto(), chiave=None) as c:
                s = await c.stato()
            self.assertEqual((s.attivo, s.autenticato, s.in_coda), (True, True, 2))

        asyncio.run(prova())

    def test_immobili_terreni_e_fabbricati(self):
        imm = {"immobili": [{"Foglio": "100", "Particella": "50", "Sub": "3", "Categoria": "B/2"}], "intestati": []}
        servizio = ServizioFinto(stati={
            "req_T_1": [{"status": "processing"}, completata("req_T_1", "T", {"immobili": [], "intestati": [],
                                                                            "error": "NESSUNA CORRISPONDENZA TROVATA"})],
            "req_F_1": [completata("req_F_1", "F", imm)],
        })

        async def prova():
            async with client(servizio) as c:
                return await c.immobili(P, attesa=0)

        terreni, fabbricati = asyncio.run(prova())
        self.assertTrue(terreni.nessuna_corrispondenza)
        self.assertEqual(fabbricati.immobili[0]["Categoria"], "B/2")
        metodo, percorso, corpo = servizio.ricevute[0]
        self.assertEqual((metodo, percorso), ("POST", "/visura"))
        self.assertEqual(corpo["codice_belfiore"], "C573")
        self.assertNotIn("tipo_catasto", corpo)  # il servizio accoda T e F

    def test_intestati_fabbricato(self):
        servizio = ServizioFinto(stati={"intestati_F_3_1": [completata(
            "intestati_F_3_1", "F", {"intestati": [{"Nominativo o denominazione": "AUSL DELLA ROMAGNA"}]})]})

        async def prova():
            async with client(servizio) as c:
                return await c.intestati(P, "F", "3", attesa=0)

        e = asyncio.run(prova())
        self.assertEqual(e.intestati[0]["Nominativo o denominazione"], "AUSL DELLA ROMAGNA")
        self.assertEqual(servizio.ricevute[0][2]["subalterno"], "3")

    def test_subalterno_controllato_prima_della_chiamata(self):
        async def prova():
            async with client(ServizioFinto()) as c:
                with self.assertRaises(ValueError):
                    await c.richiedi_intestati(P, "F")
                with self.assertRaises(ValueError):
                    await c.richiedi_intestati(P, "T", "3")

        asyncio.run(prova())

    def test_errori(self):
        async def prova():
            async with client(ServizioFinto(), chiave="sbagliata") as c:
                with self.assertRaises(VisureError):
                    await c.richiedi_immobili(P, "F")
            async with client(ServizioFinto(codice_post=429)) as c:
                with self.assertRaises(CodaPiena):
                    await c.richiedi_immobili(P, "F")
            fallita = ServizioFinto(stati={"req_F_1": [{"request_id": "req_F_1", "status": "error",
                                                       "error": "Sessione scaduta", "data": None}]})
            async with client(fallita) as c:
                with self.assertRaises(VisuraFallita):
                    await c.immobili(P, "F", attesa=0)
            async with client(ServizioFinto()) as c:  # resta "processing"
                with self.assertRaises(TempoScaduto):
                    await c.immobili(P, "F", attesa=0, tempo_massimo=0)

        asyncio.run(prova())

    def test_non_configurato_e_non_raggiungibile(self):
        with self.assertRaises(VisureError):
            VisureClient("")

        def giu(req):
            raise httpx.ConnectError("rifiutata")

        async def prova():
            async with client(giu) as c:
                with self.assertRaises(VisureError):
                    await c.stato()

        asyncio.run(prova())


if __name__ == "__main__":
    unittest.main()
