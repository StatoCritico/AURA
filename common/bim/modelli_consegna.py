"""Tabelle della consegna as built (deploy/k8s/sql/0251_bim_consegna.sql). Stessa Base di common/models.py.

Si tiene la CONSEGNA: che cosa è passato al gestionale tecnico, quando, con quali controlli. Locali e asset estratti sono la fotografia di
quella consegna, non un'anagrafica: non si modificano a mano e nessun'altra pagina li legge."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from common.bim.modelli import INTERO, adesso
from common.models import Base, TestoLungo, nuovo_id

IN_PREPARAZIONE, CONSEGNATA, ACCETTATA, RESPINTA = "in_preparazione", "consegnata", "accettata", "respinta"
STATI = {IN_PREPARAZIONE: "In preparazione", CONSEGNATA: "Consegnata al gestore", ACCETTATA: "Accettata", RESPINTA: "Respinta"}


class BimConsegnaConfig(Base):
    """Corrispondenza proprietà → colonna, classi degli asset e documenti attesi dell'ente (common/bim/consegna.py: norma)."""

    __tablename__ = "bim_consegna_config"

    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"), primary_key=True)
    dati: Mapped[dict[str, Any]] = mapped_column(JSON)
    versione: Mapped[int] = mapped_column(Integer, default=1)
    modificato_da: Mapped[str | None] = mapped_column(String(255))
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso, server_default=func.now())


class BimConsegna(Base):
    __tablename__ = "bim_consegne"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    sede_id: Mapped[int] = mapped_column(INTERO)
    contratto_id: Mapped[int] = mapped_column(INTERO)
    titolo: Mapped[str] = mapped_column(String(255))
    note: Mapped[str | None] = mapped_column(Text)
    stato: Mapped[str] = mapped_column(String(20), default=IN_PREPARAZIONE)
    versioni: Mapped[list[Any]] = mapped_column(JSON)  # id di bim_versioni
    controllo: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))  # {quando, da, punti, riepilogo}
    estratto: Mapped[str | None] = mapped_column(TestoLungo, deferred=True)  # JSON compresso (verifiche.comprimi): locali e asset
    destinatario: Mapped[str | None] = mapped_column(String(255))
    consegnata_il: Mapped[date | None] = mapped_column(Date)
    esito_il: Mapped[date | None] = mapped_column(Date)
    motivo: Mapped[str | None] = mapped_column(Text)  # perché è stata respinta
    storico: Mapped[list[Any] | None] = mapped_column(JSON(none_as_null=True))  # [{quando, chi, stato, data, nota}]
    impianti: Mapped[list[Any] | None] = mapped_column(JSON(none_as_null=True))  # [{id, chiave}] interventi aperti in Manutenzione
    versione: Mapped[int] = mapped_column(Integer, default=1)  # modifica concorrente
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, server_default=func.now())
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso, server_default=func.now())
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)


class BimConsegnaDocumento(Base):
    """Un file dell'archivio (cartelle della sede e del contratto) che fa parte della consegna: resta dov'è."""

    __tablename__ = "bim_consegne_documenti"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    consegna_id: Mapped[str] = mapped_column(ForeignKey("bim_consegne.id", ondelete="CASCADE"))
    tipo: Mapped[str] = mapped_column(String(40))  # chiave dei documenti attesi della configurazione, o «altro»
    nome: Mapped[str] = mapped_column(String(255))
    percorso: Mapped[str] = mapped_column(String(1000))  # dalla radice dell'archivio
    dimensione: Mapped[int | None] = mapped_column(INTERO)
    copre: Mapped[dict[str, Any]] = mapped_column(JSON)  # {modo: tutto|tipi|asset, valori: [...]}
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, server_default=func.now())
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
