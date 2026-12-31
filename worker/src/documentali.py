"""Tabelle di estrazione, linee guida e controllo prima della firma (31/12/2026): lavori lunghi un passo alla volta sulla coda «assistente».

Un messaggio {"documentale": "tabelle" | "linee" | "revisioni" | "controllo_firma", "id"} fa un solo passo (una cella, una regola, un gruppo di
controlli); se ce n'è un altro il messaggio torna in coda, dietro alle domande degli utenti all'assistente. Lo stato è nel database: dopo un
arresto la manutenzione ripubblica i lavori fermi."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from common import letture
from common.controllo_firma import lavoro as controllo_firma
from common.linee_guida import lavoro as linee_guida
from common.tabelle_estrazione import lavoro as tabelle

log = logging.getLogger("worker.documentali")

PASSI = {
    "tabelle": tabelle.passo,
    "linee": linee_guida.passo_regole,
    "revisioni": linee_guida.passo_revisione,
    "controllo_firma": controllo_firma.passo,
}


class LavoriDocumentali:
    def __init__(self, sessionmaker, settings, llm, documenti, rag_http, normattiva):
        self.contesto = letture.Contesto(sessionmaker, settings, llm, documenti, rag_http, normattiva)

    async def gestisci(self, dati: dict[str, Any]) -> int | None:
        """Un passo. None: niente altro da fare; altrimenti i secondi prima del passo successivo."""
        passo = PASSI.get(dati["documentale"])
        if passo is None:
            log.warning("Lavoro sconosciuto: %s", dati["documentale"])
            return None
        return await passo(self.contesto, dati["id"])

    async def fermi(self, attesa: timedelta) -> list[dict[str, str]]:
        """I messaggi dei lavori che nessuno sta portando avanti (messaggio perso, worker riavviato)."""
        limite = letture.ora() - attesa
        async with self.contesto.sessionmaker() as db:
            trovati = [("tabelle", i) for i in await tabelle.fermi(db, limite)]
            trovati += await linee_guida.fermi(db, limite)
            trovati += [("controllo_firma", i) for i in await controllo_firma.fermi(db, limite)]
        return [{"documentale": nome, "id": i} for nome, i in trovati]
