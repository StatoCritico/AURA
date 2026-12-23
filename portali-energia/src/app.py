# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 zornade (https://zornade.com) – visura-api
# Copyright (C) 2026 AURA, versione modificata
#
# Derivato da visura-api di zornade (https://github.com/zornade/visura-api), AGPL-3.0-only:
# servizio FastAPI con chiave API e logout allo spegnimento.
# Modifiche: ripreso da visure-sister/src/app.py; rotte dei portali dell'energia (progettazione/aura_energia_curve.md).
# AGPL §13: chi offre in rete una versione modificata deve renderne disponibile il sorgente.
"""Servizio portali-energia: FastAPI, un solo processo (lo stato delle sessioni è in memoria)."""

from __future__ import annotations

import hmac
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response

from .config import Config
from .lavori import GestoreLavori
from .sessioni import ErroreSessione, GestoreSessioni, valida_comando

log = logging.getLogger("portali.app")

NOTA_LICENZA = (
    "Derivato da visura-api di zornade (https://github.com/zornade/visura-api), AGPL-3.0-only"
)


def _configura_log(livello: str) -> None:
    logging.basicConfig(
        level=getattr(logging, livello, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def crea_app(config: Config | None = None) -> FastAPI:
    @asynccontextmanager
    async def ciclo_di_vita(app: FastAPI):
        cfg = config or Config.da_ambiente()
        _configura_log(cfg.log_level)
        app.state.config = cfg
        sessioni = GestoreSessioni(cfg)
        lavori = GestoreLavori(cfg, sessioni)
        app.state.sessioni = sessioni
        app.state.lavori = lavori
        try:
            await sessioni.avvia()
        except Exception as e:
            log.error("Avvio del browser non riuscito: %s", e)
        await lavori.avvia()
        log.info("Servizio portali-energia avviato. %s", NOTA_LICENZA)
        try:
            yield
        finally:
            log.info("Spegnimento: logout delle sessioni aperte")
            await lavori.ferma()
            await sessioni.ferma()

    app = FastAPI(title="AURA – portali dell'energia", version="1.0.0", lifespan=ciclo_di_vita,
                  description=NOTA_LICENZA, docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(ErroreSessione)
    async def _errore(_req: Request, e: ErroreSessione):
        return JSONResponse({"detail": e.messaggio}, status_code=e.codice)

    @app.exception_handler(RequestValidationError)
    async def _validazione(_req: Request, e: RequestValidationError):
        # mai rimandare (né registrare) i valori ricevuti: solo dove e perché
        errori = [{"campo": ".".join(str(x) for x in err.get("loc", ())), "errore": err.get("type")} for err in e.errors()]
        return JSONResponse({"detail": "richiesta non valida", "errori": errori}, status_code=422)

    async def chiave(request: Request) -> None:
        attesa = request.app.state.config.api_key.encode()
        data = (request.headers.get("x-api-key") or "").encode()
        if not hmac.compare_digest(data, attesa):
            raise ErroreSessione(401, "chiave API mancante o errata")

    def S(request: Request) -> GestoreSessioni:
        return request.app.state.sessioni

    def L(request: Request) -> GestoreLavori:
        return request.app.state.lavori

    async def corpo_json(request: Request):
        try:
            return await request.json()
        except Exception:
            raise ErroreSessione(422, "corpo JSON non valido") from None

    def descrivi(request: Request, sess) -> dict:
        return sess.descrivi(request.app.state.config.inattivita_minuti)

    # ------------------------------------------------------------------ salute
    @app.get("/health")
    async def salute(request: Request):
        s = S(request)
        return {"status": "ok", "sessioni": len(s.attive()), "browser": s.browser_attivo()}

    # ---------------------------------------------------------------- sessioni
    @app.post("/sessioni", dependencies=[Depends(chiave)])
    async def apri_sessione(request: Request):
        corpo = await corpo_json(request)
        if not isinstance(corpo, dict):
            raise ErroreSessione(422, "corpo non valido")
        utente = corpo.get("utente")
        utente = str(utente).strip() if isinstance(utente, (str, int)) and not isinstance(utente, bool) else ""
        sess, nuova = await S(request).apri(utente, corpo.get("canale"))
        return JSONResponse({**descrivi(request, sess)}, status_code=201 if nuova else 200)

    @app.get("/sessioni", dependencies=[Depends(chiave)])
    async def sessione_utente(request: Request, utente: str = Query(..., max_length=100)):
        sess = S(request).per_utente(utente)
        return {"sessione": descrivi(request, sess) if sess else None}

    @app.get("/sessioni/{sessione_id}", dependencies=[Depends(chiave)])
    async def stato_sessione(request: Request, sessione_id: str):
        return descrivi(request, S(request).trova(sessione_id))

    @app.get("/sessioni/{sessione_id}/schermo", dependencies=[Depends(chiave)])
    async def schermo(request: Request, sessione_id: str, dopo: int | None = Query(None, ge=0)):
        s = S(request)
        sess = s.trova(sessione_id)
        esito = await s.schermo(sess, dopo)
        if esito is None:
            return Response(status_code=204, headers={"X-Schermo-N": str(sess.n_schermo)})
        n, dati = esito
        return Response(dati, media_type="image/jpeg",
                        headers={"X-Schermo-N": str(n), "Cache-Control": "no-store"})

    @app.post("/sessioni/{sessione_id}/input", dependencies=[Depends(chiave)], status_code=204)
    async def input_sessione(request: Request, sessione_id: str):
        # Il corpo può contenere nome utente, password, codici: non va MAI nei log.
        s = S(request)
        sess = s.trova(sessione_id)
        comando = valida_comando(await corpo_json(request))
        await s.input(sess, comando)
        return Response(status_code=204)

    @app.post("/sessioni/{sessione_id}/esci", dependencies=[Depends(chiave)])
    async def esci(request: Request, sessione_id: str):
        s = S(request)
        sess = s.trova(sessione_id)
        await s.esci(sess)
        return {"sessione_id": sess.id, "stato": sess.stato}

    # ------------------------------------------- file scaricati dall'utente nella pagina
    @app.get("/sessioni/{sessione_id}/raccolti/{nome}", dependencies=[Depends(chiave)])
    async def raccolto(request: Request, sessione_id: str, nome: str):
        s = S(request)
        return FileResponse(s.raccolto(s.trova(sessione_id), nome)["percorso"], media_type="text/csv", filename=nome)

    @app.delete("/sessioni/{sessione_id}/raccolti/{nome}", dependencies=[Depends(chiave)], status_code=204)
    async def togli_raccolto(request: Request, sessione_id: str, nome: str):
        s = S(request)
        s.togli_raccolto(s.trova(sessione_id), nome)
        return Response(status_code=204)

    # ------------------------------------------------------------------- lavori
    @app.post("/sessioni/{sessione_id}/lavori", dependencies=[Depends(chiave)])
    async def nuovo_lavoro(request: Request, sessione_id: str):
        sess = S(request).trova(sessione_id)
        lavoro = L(request).crea(sess, await corpo_json(request))
        return JSONResponse({"lavoro_id": lavoro.id, "stato": lavoro.stato, "totale": lavoro.totale}, status_code=202)

    @app.get("/lavori/{lavoro_id}", dependencies=[Depends(chiave)])
    async def stato_lavoro(request: Request, lavoro_id: str):
        return L(request).trova(lavoro_id).descrivi()

    @app.post("/lavori/{lavoro_id}/riprendi", dependencies=[Depends(chiave)])
    async def riprendi_lavoro(request: Request, lavoro_id: str):
        return L(request).riprendi(lavoro_id).descrivi()

    @app.post("/lavori/{lavoro_id}/ferma", dependencies=[Depends(chiave)])
    async def ferma_lavoro(request: Request, lavoro_id: str):
        return (await L(request).ferma_lavoro(lavoro_id)).descrivi()

    @app.get("/lavori/{lavoro_id}/file/{nome}", dependencies=[Depends(chiave)])
    async def file_lavoro(request: Request, lavoro_id: str, nome: str):
        return FileResponse(L(request).file(lavoro_id, nome), media_type="text/csv", filename=nome)

    @app.delete("/lavori/{lavoro_id}", dependencies=[Depends(chiave)])
    async def cancella_lavoro(request: Request, lavoro_id: str):
        lavoro = await L(request).cancella(lavoro_id)
        return {"lavoro_id": lavoro.id, "stato": lavoro.stato, "file_cancellati": True}

    return app


app = crea_app()
