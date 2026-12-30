"""Rilievi della voce BIM: nuvole di punti (deploy/k8s/sql/0222_bim_nuvole.sql). Stessa Base di common/models.py."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from common.bim.modelli import INTERO, BimImpostazioni, _Coda, _creato, _ente, _id, adesso
from common.models import Base

# impostazioni dell'ente, sotto «nuvole» in bim_impostazioni.dati
LIMITI: dict[str, int] = {
    "dimensione_massima_mb": 4096,  # file di un rilievo
    "punti_letti_massimi": 500_000_000,  # punti nel file: oltre non si comincia nemmeno
    "punti_massimi": 20_000_000,  # punti conservati dopo lo sfoltimento (12 byte l'uno: 240 MB)
    "spazio_totale_mb": 10_240,  # tutti i rilievi dell'ente, originali compresi; 0 = nessun limite
    "passo_mm": 5,  # sfoltimento proposto: un punto ogni tanti millimetri
    "memoria_mb": 1000,  # del processo che prepara la nuvola
}
MINIMI = {"dimensione_massima_mb": 1, "punti_letti_massimi": 1000, "punti_massimi": 1000, "spazio_totale_mb": 0, "passo_mm": 0, "memoria_mb": 512}
MASSIMI = {"dimensione_massima_mb": 200_000, "punti_letti_massimi": 5_000_000_000, "punti_massimi": 300_000_000,
           "spazio_totale_mb": 100_000_000, "passo_mm": 1000, "memoria_mb": 64_000}  # fmt: skip


class BimNuvola(_Coda, Base):
    """Un rilievo; è anche la coda delle preparazioni del worker (worker/src/bim_nuvole.py)."""

    __tablename__ = "bim_nuvole"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    sede_id: Mapped[int | None] = mapped_column(INTERO)
    padiglione_id: Mapped[int | None] = mapped_column(INTERO)
    titolo: Mapped[str] = mapped_column(String(255))
    data_rilievo: Mapped[date | None] = mapped_column(Date)
    eseguito_da: Mapped[str | None] = mapped_column(String(255))
    note: Mapped[str | None] = mapped_column(Text)
    nome_file: Mapped[str] = mapped_column(String(255))
    formato: Mapped[str] = mapped_column(String(10))
    dimensione: Mapped[int] = mapped_column(INTERO)
    origine_percorso: Mapped[str | None] = mapped_column(String(1000))
    conserva_originale: Mapped[bool] = mapped_column(Boolean, default=True)
    unita: Mapped[str] = mapped_column(String(5), default="m")
    asse_su: Mapped[str] = mapped_column(String(1), default="z")
    passo_mm: Mapped[float] = mapped_column(Numeric(8, 2, asdecimal=False), default=5)
    cartella: Mapped[str] = mapped_column(String(400))
    punti_originali: Mapped[int | None] = mapped_column(INTERO)
    punti: Mapped[int | None] = mapped_column(INTERO)
    spazio_originale: Mapped[int] = mapped_column(INTERO, default=0)
    spazio_dati: Mapped[int] = mapped_column(INTERO, default=0)
    avanzamento: Mapped[int] = mapped_column(Integer, default=0)
    statistiche: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    allineamento: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    impronta: Mapped[str | None] = mapped_column(String(36))
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    preparata_il: Mapped[datetime | None] = mapped_column(DateTime)
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
    liberata_il: Mapped[datetime | None] = mapped_column(DateTime)


async def limiti_ente(sessione, ente_id: str) -> dict[str, int]:
    riga = await sessione.get(BimImpostazioni, ente_id)
    salvati = ((riga.dati if riga else None) or {}).get("nuvole") or {}
    return {k: salvati.get(k, v) for k, v in LIMITI.items()}
