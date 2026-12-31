"""Un esame dall'inizio alla fine (worker): legge il file, interroga il modello, applica le regole, salva l'esito. Mai una chiamata al modello o all'OCR con una
transazione aperta."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Any

from pa_common import ingresso

from common.garanzie import esame as E
from common.garanzie import modelli as M
from common.garanzie.calcolo import dovuto
from common.garanzie.dati import leggi


async def esegui(sessionmaker, sessionmaker_dati, esame: M.EsameGaranzia, contenuto: bytes, llm: Any, ente_nome: str,
                 rag: Callable[[], Awaitable[list[str]]] | None = None) -> dict[str, Any]:  # fmt: skip
    pdf = (await asyncio.to_thread(ingresso.verifica, contenuto, esame.nome, {".pdf"})).contenuto  # toglie la busta .p7m
    testo = await E.leggi_pagine(pdf, rag)
    e = await E.estrai(testo, llm, esame.tipo)
    firme, errore = await asyncio.to_thread(E.firme_del_file, contenuto)
    async with sessionmaker() as db, sessionmaker_dati() as dbd:
        d = await leggi(db, dbd, esame.ente_id, [esame.contratto_id])
    p = d.posizioni.get(esame.contratto_id)
    if p is None:
        raise ValueError("Il contratto non c'è più")
    stesse = [g for g in d.di(p.id) if g.tipo == e.tipo and g.stato == M.ATTIVA and g.id != esame.garanzia_id]
    propria = next((g for g in d.di(p.id) if g.id == esame.garanzia_id), None)
    if propria is not None and propria.tipo != e.tipo:
        propria = None
    v = e.dati.get("decorrenza", {}).get("valore")
    if propria is None and e.tipo:  # serve per gli interessi e per le scelte già scritte su una garanzia dello stesso tipo
        propria = M.Garanzia(tipo=e.tipo, decorrenza=v)
    contesto = E.Contesto(p, ente_nome, dovuto(p, e.tipo, propria, d.tassi) if e.tipo else None, sum((Decimal(str(g.importo_prestato or 0)) for g in stesse), Decimal(0)), firme, errore)
    return E.valuta(e, contesto)
