"""Controllo delle pagine degli obblighi (worker, di notte o con «Controlla ora») e salvataggio delle righe lette."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.trasparenza_sito import lettura as L
from common.trasparenza_sito.modelli import Obbligo, Pubblicato

log = logging.getLogger("common.trasparenza_sito")
Lettore = Callable[[str, str | None], Awaitable[L.Lettura]]


def _taglia(s: str | None, n: int) -> str | None:
    return s[:n] if s else None


async def _leggi(lettore: Lettore, url: str | None, filtro: str | None) -> tuple[dict | None, L.Lettura | None]:
    if not url:
        return None, None
    try:
        letta = await lettore(url, filtro)
        return letta.riepilogo(), letta
    except L.PaginaNonLetta as e:
        return {"esito": "errore", "messaggio": str(e)[:300]}, None
    except Exception as e:  # noqa: BLE001 - una pagina che non si legge non ferma le altre
        log.exception("Lettura di %s non riuscita", url)
        return {"esito": "errore", "messaggio": f"Errore nella lettura ({type(e).__name__})"}, None


async def controlla(sessioni, obbligo_id: int, lettore: Lettore = L.leggi) -> str | None:
    """Controlla un obbligo; restituisce l'esito (ok, vuota, errore) o None se non ha indirizzi. Durante la lettura del
    sito (decine di secondi) nessuna transazione resta aperta. Se la lettura non riesce le righe di prima restano."""
    async with sessioni() as db:
        o = await db.get(Obbligo, obbligo_id)
        if o is None:
            return None
        url, portale, filtro, tabella, ente = o.url, o.url_portale, o.filtro, o.tabella, o.ente_id
    esito, letta = await _leggi(lettore, url, filtro)
    esito_portale, _ = await _leggi(lettore, portale, filtro)
    async with sessioni() as db:
        o = await db.get(Obbligo, obbligo_id)
        if o is None:
            return None
        if o.url != url or o.url_portale != portale or o.filtro != filtro:
            return None  # cambiato durante la lettura: resta richiesto, si rilegge al prossimo giro
        # con un errore si tiene l'ultima data nota
        if esito is not None and esito["esito"] == "errore" and o.controllo:
            esito = {**esito, "ultima": o.controllo.get("ultima"), "elementi": o.controllo.get("elementi")}
        o.controllo, o.controllo_portale = esito, esito_portale
        o.controllato_il, o.richiesto_il = datetime.now(), None
        if tabella and letta is not None and letta.forma == "tabella":
            await _salva_righe(db, ente, obbligo_id, letta.righe)
        await db.commit()
    return (esito or {}).get("esito")


async def _salva_righe(db: AsyncSession, ente_id: str, obbligo_id: int, righe: list[L.Riga]) -> None:
    await db.execute(delete(Pubblicato).where(Pubblicato.obbligo_id == obbligo_id))
    db.add_all([
        Pubblicato(ente_id=ente_id, obbligo_id=obbligo_id, riga=r.riga[:80], cig=_taglia(r.cig, 40), data=r.data,
                   tipo=_taglia(r.tipo, 255), oggetto=r.oggetto or None, link_bdncp=_taglia(r.link_bdncp, 1000),
                   link_documento=_taglia(r.link_documento, 1000), link_dettaglio=_taglia(r.link_dettaglio, 1000))
        for r in righe
    ])  # fmt: skip


async def da_controllare(db: AsyncSession, ente_id: str, soglia: datetime | None) -> list[int]:
    """Obblighi attivi con un indirizzo: quelli chiesti con «Controlla ora», quelli mai controllati e, con [soglia]
    (l'ora del giro notturno di oggi), quelli controllati prima di allora."""
    dovuto = Obbligo.richiesto_il.is_not(None) | Obbligo.controllato_il.is_(None)
    if soglia is not None:
        dovuto = dovuto | (Obbligo.controllato_il < soglia)
    q = select(Obbligo.id).where(Obbligo.ente_id == ente_id, Obbligo.attivo.is_(True), dovuto,
                                 Obbligo.url.is_not(None) | Obbligo.url_portale.is_not(None))  # fmt: skip
    return list((await db.scalars(q.order_by(Obbligo.ordine, Obbligo.id))).all())
