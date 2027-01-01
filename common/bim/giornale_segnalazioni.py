"""Segnalazioni nate dal giornale dei lavori (31/12/2026, progettazione/aura_bim_consegna.md).

Da una lavorazione, da un testo della pagina (disposizioni, osservazioni, annotazioni) o da una foto si apre una segnalazione già
compilata: [proposta]. Il legame sta in una tabella sua, perché una pagina chiusa non cambia più: aprire una segnalazione non
tocca la pagina né la sua impronta. La riga è copiata nel legame com'era in quel momento: in una bozza può ancora cambiare."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Mapped, mapped_column

from common.bim import giornale as G
from common.bim.modelli import BimGiornale, BimSegnalazione, adesso
from common.models import Base, nuovo_id

ORIGINE = "giornale"  # BimSegnalazione.origine
FOTO = ("image/jpeg", "image/png", "image/webp", "image/heic")
MAX_TITOLO = 120
MAX_GUID = 20  # GUID degli elementi scritti nella descrizione


class BimGiornaleSegnalazione(Base):
    __tablename__ = "bim_giornale_segnalazioni"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    giornale_id: Mapped[str] = mapped_column(ForeignKey("bim_giornale.id", ondelete="CASCADE"))
    segnalazione_id: Mapped[str] = mapped_column(ForeignKey("bim_segnalazioni.id", ondelete="CASCADE"), unique=True)
    parte: Mapped[str] = mapped_column(String(40))
    riga: Mapped[int | None] = mapped_column(Integer)
    allegato_id: Mapped[str | None] = mapped_column(String(36))
    testo: Mapped[str | None] = mapped_column(Text)
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, server_default=func.now())


class RigaNonTrovata(ValueError):
    """Messaggio per l'utente."""


def nome_parte(parte: str) -> str:
    if parte.startswith("annotazioni."):
        return G.ANNOTAZIONI.get(parte.split(".", 1)[1], "Annotazione")
    return {"lavorazioni": "Lavorazione", "disposizioni": "Disposizioni e ordini di servizio", "osservazioni": "Osservazioni", "allegato": "Foto o allegato"}[parte]


def _titolo(testo: str) -> str:
    primo = " ".join(next((r for r in testo.splitlines() if r.strip()), "").split())
    if len(primo) <= MAX_TITOLO:
        return primo
    return primo[: MAX_TITOLO - 1].rsplit(" ", 1)[0].rstrip(",;:.") + "…"


def proposta(pagina, allegati: list, parte: str, riga: int | None = None, allegato_id: str | None = None) -> dict[str, Any]:
    """La segnalazione come si propone: niente di scritto finché l'utente non conferma. `testo` è la riga della pagina; `foto` sono gli
    allegati della pagina, `scelta` quelli da collegare."""
    luogo, elementi, scelti = None, [], [a.id for a in allegati if a.tipo in FOTO]
    if parte == "lavorazioni":
        righe = pagina.lavorazioni or []
        if riga is None or not 0 <= riga < len(righe):
            raise RigaNonTrovata("Quella lavorazione non è più nella pagina: riaprirla e riprovare")
        testo, luogo, elementi = righe[riga].get("testo") or "", righe[riga].get("luogo"), righe[riga].get("elementi") or []
    elif parte in ("disposizioni", "osservazioni"):
        testo = getattr(pagina, parte) or ""
    elif parte.startswith("annotazioni.") and parte.split(".", 1)[1] in G.ANNOTAZIONI:
        testo = (pagina.annotazioni or {}).get(parte.split(".", 1)[1]) or ""
    elif parte == "allegato":
        a = next((a for a in allegati if a.id == allegato_id), None)
        if a is None:
            raise RigaNonTrovata("Quell'allegato non è più nella pagina")
        testo, scelti = a.nome, [a.id]
    else:
        raise RigaNonTrovata("Parte del giornale sconosciuta")
    if not testo.strip():
        raise RigaNonTrovata(f"«{nome_parte(parte)}» è vuoto: scriverlo e salvare la pagina prima di segnalare")
    descrizione = [] if parte == "allegato" else [testo.strip()]
    if luogo:
        descrizione.append(f"Dove: {luogo}")
    if guid := [e["guid"] for e in elementi if e.get("guid")]:
        altri = f" e altri {len(guid) - MAX_GUID}" if len(guid) > MAX_GUID else ""
        descrizione.append(f"Elementi del modello: {', '.join(guid[:MAX_GUID])}{altri}")
    descrizione.append(f"Dal giornale dei lavori, pagina n. {pagina.progressivo} del {pagina.data:%d/%m/%Y} ({nome_parte(parte).lower()}).")
    return {
        "parte": parte, "riga": riga if parte == "lavorazioni" else None, "allegato_id": allegato_id if parte == "allegato" else None, "testo": testo.strip(),
        "titolo": f"Foto del giornale del {pagina.data:%d/%m/%Y}" if parte == "allegato" else _titolo(testo),
        "descrizione": "\n".join(descrizione), "contratto_id": pagina.contratto_id, "sede_id": pagina.sede_id,
        "versioni": sorted({e["versione"] for e in elementi if e.get("versione")}),
        "foto": [{"id": a.id, "nome": a.nome, "tipo": a.tipo, "scelta": a.id in scelti} for a in allegati],
    }  # fmt: skip


async def di_pagine(db, ente_id: str, pagine: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Le segnalazioni nate da ogni pagina, in ordine di numero e con lo stato di adesso; quelle eliminate non ci sono."""
    per: dict[str, list[dict[str, Any]]] = {}
    if not pagine:
        return per
    q = (select(BimGiornaleSegnalazione, BimSegnalazione).join(BimSegnalazione, BimSegnalazione.id == BimGiornaleSegnalazione.segnalazione_id)
         .where(BimGiornaleSegnalazione.ente_id == ente_id, BimGiornaleSegnalazione.giornale_id.in_(pagine), BimSegnalazione.eliminato_il.is_(None))
         .order_by(BimSegnalazione.numero))  # fmt: skip
    for x, s in await _righe(db, q):
        per.setdefault(x.giornale_id, []).append({
            "id": s.id, "numero": s.numero, "titolo": s.titolo, "stato": s.stato, "assegnato_a": s.assegnato_a, "sede_id": s.sede_id,
            "scadenza": s.scadenza.isoformat() if s.scadenza else None, "parte": x.parte, "parte_nome": nome_parte(x.parte), "riga": x.riga,
            "allegato_id": x.allegato_id, "testo": x.testo})  # fmt: skip
    return per


async def origine(db, ente_id: str, segnalazione_id: str) -> dict[str, Any] | None:
    """Il giorno del giornale da cui è nata la segnalazione, per tornarci."""
    q = (select(BimGiornaleSegnalazione, BimGiornale).join(BimGiornale, BimGiornale.id == BimGiornaleSegnalazione.giornale_id)
         .where(BimGiornaleSegnalazione.ente_id == ente_id, BimGiornaleSegnalazione.segnalazione_id == segnalazione_id))  # fmt: skip
    for x, p in await _righe(db, q):
        return {"pagina_id": p.id, "progressivo": p.progressivo, "data": p.data.isoformat(), "contratto_id": p.contratto_id,
                "parte": x.parte, "parte_nome": nome_parte(x.parte), "testo": x.testo}  # fmt: skip
    return None


async def _righe(db, q) -> list:
    """Vuoto se manca la tabella (migrazione 0270): giornale e segnalazioni funzionano lo stesso."""
    try:
        async with db.begin_nested():
            return list((await db.execute(q)).all())
    except DBAPIError:
        return []
