"""Tabelle del computo dal modello IFC e dalla pianta DXF (migrazioni 0278 e 0279, progettazione/aura_computi_ifc_chat.md)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from common.contabilita.modelli import IdLungo, _Comune, _ente
from common.models import Base


class RegolaComputo(_Comune, Base):
    """Regola dell'ente: quali elementi di un modello IFC, quale quantità, quale voce. La voce si ritrova per `voce_chiave` nel prezzario
    di ogni computo, così la regola vale anche con l'edizione dell'anno dopo."""

    __tablename__ = "contab_computi_regole"

    ente_id: Mapped[str] = _ente()
    nome: Mapped[str] = mapped_column(String(200))
    filtri: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)  # quelli di BIM -> Esplora
    modo: Mapped[str] = mapped_column(String(10), default="tutti")
    misura: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # tipo, campo, grandezza, fattore, fattore_um, percentuale, detrazione
    raggruppa: Mapped[str] = mapped_column(String(10), default="elemento")
    categoria: Mapped[str | None] = mapped_column(String(255))  # del computo
    prezzario_id: Mapped[str | None] = mapped_column(String(36))  # da cui si è scelta la voce
    voce_codice: Mapped[str] = mapped_column(String(80))
    voce_chiave: Mapped[str] = mapped_column(String(80))
    voce_descrizione: Mapped[str | None] = mapped_column(String(500))
    voce_um: Mapped[str | None] = mapped_column(String(30))
    versione: Mapped[int] = mapped_column(Integer, default=1)


class PiantaComputo(_Comune, Base):
    """Una pianta DXF conservata con un computo. Le versioni della stessa pianta hanno la stessa `radice_id` (l'id della prima)."""

    __tablename__ = "contab_computi_piante"

    ente_id: Mapped[str] = _ente()
    bozza_id: Mapped[str] = mapped_column(String(36), index=True)  # contab_bozze.id
    radice_id: Mapped[str] = mapped_column(String(36), index=True)
    numero: Mapped[int] = mapped_column(Integer, default=1)
    nome_file: Mapped[str] = mapped_column(String(255))
    percorso: Mapped[str] = mapped_column(String(400))
    sha256: Mapped[str] = mapped_column(String(64))
    dimensione: Mapped[int] = mapped_column(IdLungo)
    parametri: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # unità, ruoli dei layer, altezze, lavori, correzioni per chiave
    elementi: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)  # locali, aperture e muri letti, con la chiave stabile
    chiavi: Mapped[dict[str, list[str]]] = mapped_column(JSON, default=dict)  # righe prodotte per ogni lavoro
