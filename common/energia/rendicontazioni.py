"""Energia – registro delle rendicontazioni annuali ad altri enti (migrazione 0147). Per ora solo la Regione.

Che cosa si comunica e come lo dirà l'ufficio: qui ci sono scadenza, stato, invio e file, nessun contenuto.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import Date, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from common.energia.registro import Tabella
from common.nocobase.modelli import BaseNocobase, _i, _id, _Sistema

DESTINATARI = ("Regione", "Altro")
STATI = ("da preparare", "in preparazione", "inviata", "da integrare", "chiusa", "non dovuta")


class RendicontazioneEnergia(_Sistema, BaseNocobase):
    """Comunicazione annuale a un altro ente."""

    __tablename__ = "energia_rendicontazioni"

    id: Mapped[int] = _id()
    destinatario: Mapped[str] = mapped_column(String(20), default="Regione", info=_i(
        "Destinatario", tipo="scelta", opzioni=list(DESTINATARI)))
    anno: Mapped[int] = mapped_column(SmallInteger, info=_i("Anno", minimo=2000, massimo=2100))
    oggetto: Mapped[str] = mapped_column(String(255), info=_i("Oggetto"))
    periodo: Mapped[str | None] = mapped_column(String(100), info=_i("Periodo dei dati", aiuto="Es. anno 2025, primo semestre 2026"))
    scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Scadenza"))
    stato: Mapped[str] = mapped_column(String(20), default="da preparare", info=_i("Stato", tipo="scelta", opzioni=list(STATI)))
    data_invio: Mapped[date | None] = mapped_column(Date, info=_i("Data di invio"))
    protocollo: Mapped[str | None] = mapped_column(String(60), info=_i("Protocollo"))
    file: Mapped[str | None] = mapped_column(String(400), info=_i("File", aiuto="Percorso del file inviato"))


TABELLE: dict[str, Tabella] = {
    "energia_rendicontazioni": Tabella(RendicontazioneEnergia, "rendicontazioni", "anno", lambda o: f"{o.anno} – {o.oggetto}"),
}


async def prepara(sessione, tabella: str, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    """Con la data di invio, una comunicazione ancora da preparare diventa «inviata»."""
    v = dict(valori)
    if v.get("data_invio") and "stato" not in v and (attuale is None or attuale.stato in STATI[:2]):
        v["stato"] = "inviata"
    return v
