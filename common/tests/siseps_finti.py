"""ReportER finto per i test di SISEPS: risponde con le risposte VERE registrate il 19/12/2026 dal giro di
common/siseps/aggiorna.py per l'AUSL della Romagna (anno più recente), ridotte (tabella regionale dei posti letto
limitata ai presidi della Romagna e a uno di Piacenza, che il filtro sull'azienda deve scartare).
File: common/tests/dati/siseps/reporter_romagna.json.gz ({chiave della richiesta: {stato, json}}).

`prepara_database()` crea un database SQLite con l'ente «ausl» (Azienda USL della Romagna), fa il giro sul
ReportER finto e aggiunge tre abbinamenti alle sedi (Cattolica → 5CAT; Riccione → 5RIC e 5RI2).
"""

from __future__ import annotations

import gzip
import json
from datetime import datetime
from pathlib import Path

import httpx

FILE = Path(__file__).with_name("dati") / "siseps" / "reporter_romagna.json.gz"
ADESSO = datetime(2026, 12, 19, 3, 0, 0)


def chiave(richiesta: httpx.Request) -> str:
    corpo = richiesta.content.decode() if richiesta.content else ""
    if corpo:
        corpo = json.dumps(json.loads(corpo), sort_keys=True, ensure_ascii=False)
    query = "&".join(sorted(str(richiesta.url.query, "utf-8").split("&"))) if richiesta.url.query else ""
    return f"{richiesta.method} {richiesta.url.path}?{query} {corpo}"


def registrazione() -> dict[str, dict]:
    with gzip.open(FILE, "rt", encoding="utf-8") as f:
        return json.load(f)


class ReporterFinto(httpx.AsyncBaseTransport):
    """Trasporto httpx che risponde con le risposte registrate; [modifica] cambia una risposta (variazioni),
    [guasto] fa fallire tutte le richieste (rete giù). Le richieste non registrate: 404."""

    def __init__(self, dati: dict[str, dict] | None = None):
        self.dati = dati if dati is not None else registrazione()
        self.richieste: list[str] = []
        self.guasto = False

    async def handle_async_request(self, richiesta: httpx.Request) -> httpx.Response:
        k = chiave(richiesta)
        self.richieste.append(k)
        if self.guasto:
            raise httpx.ConnectError("rete giù (finta)")
        voce = self.dati.get(k)
        if voce is None:
            return httpx.Response(404, json={"status": "NOT_FOUND", "content": "richiesta non registrata"})
        return httpx.Response(voce["stato"], json=voce["json"])


def client_finto(trasporto: ReporterFinto | None = None):
    from common.siseps import reporter as R

    trasporto = trasporto or ReporterFinto()
    return R.ClientReporter(httpx.AsyncClient(transport=trasporto, base_url="https://reporter.example"), pausa=0), trasporto


def impostazioni_prova(**altro):
    from common.config import Settings

    return Settings(_env_file=None, **{"siseps_giorni": 7, "siseps_ora": 2, **altro})


async def prepara_database(url: str = "sqlite+aiosqlite://"):
    """(motore, sessioni, ente_id) con la copia locale scaricata dal ReportER finto e tre abbinamenti."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from common.models import Base, Ente
    from common.siseps import aggiorna as A
    from common.siseps import modelli as M

    motore = create_async_engine(url)
    async with motore.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    sessioni = async_sessionmaker(motore, expire_on_commit=False)
    async with sessioni() as db:
        ente = Ente(codice="ausl", nome="Azienda USL della Romagna", dati_json={}, moduli_json=[])
        db.add(ente)
        await db.flush()
        db.add(M.SisepsImpostazioni(ente_id=ente.id, attivo=True, anni=1, stato={}))
        await db.commit()
        ente_id = ente.id
    client, _t = client_finto()
    await A.giro(sessioni, impostazioni_prova(), client=client, adesso=lambda: ADESSO)
    async with sessioni() as db:
        from sqlalchemy import select

        st = {s.nome: s for s in (await db.scalars(select(M.SisepsStruttura).where(
            M.SisepsStruttura.livello == M.STABILIMENTO))).all()}  # fmt: skip
        for nome, sede_id, codice, den in (("OSPEDALE CATTOLICA", 51, "5CAT", "Ospedale Cervesi Cattolica"),
                                           ("OSPEDALE RICCIONE", 52, "5RIC", "Ospedale Ceccarini Riccione"),
                                           ("OSPEDALE RICCIONE", 53, "5RI2", "Riccione padiglione nuovo")):  # fmt: skip
            db.add(M.SisepsAbbinamento(ente_id=ente_id, struttura_id=st[nome].id, sede_id=sede_id, sede_codice=codice,
                                       sede_denominazione=den, sede_comune=st[nome].comune, origine=M.MANUALE,
                                       confermato=True))  # fmt: skip
        await db.commit()
    return motore, sessioni, ente_id
