"""BIM: correzioni dei dati di un IFC da Excel (deploy/k8s/sql/0252_bim_correzioni.sql). Stessa Base di common/models.py."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from common.bim.modelli import _Coda, _creato, _ente, _id, adesso
from common.models import Base

# a che punto è una correzione: ognuna è anche un lavoro della coda (stato: in_coda, in_corso, pronto, errore)
LETTURA, DA_COMPILARE, ANTEPRIMA, SCRITTURA, FATTA = "lettura", "da_compilare", "anteprima", "scrittura", "fatta"


class BimCorrezione(_Coda, Base):
    """Un giro di correzione: elementi scelti, Excel esportato, Excel ricaricato, versione nuova. Coda di worker/src/bim_correzioni.py."""

    __tablename__ = "bim_correzioni"

    id: Mapped[str] = _id()
    ente_id: Mapped[str] = _ente()
    modello_id: Mapped[str] = mapped_column(String(36))
    versione_id: Mapped[str] = mapped_column(String(36))  # quella che si corregge
    titolo: Mapped[str] = mapped_column(String(255))
    origine: Mapped[str] = mapped_column(String(20), default="filtro")  # filtro, codici
    richiesta: Mapped[dict[str, Any]] = mapped_column(JSON)  # filtri, modo, colonne
    elementi: Mapped[int] = mapped_column(Integer, default=0)
    cartella: Mapped[str] = mapped_column(String(400))
    fase: Mapped[str] = mapped_column(String(20), default=LETTURA)
    nome_file: Mapped[str | None] = mapped_column(String(255))  # l'Excel ricaricato
    riepilogo: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # dell'anteprima
    svuota: Mapped[bool] = mapped_column(Boolean, default=False)  # le celle svuotate cancellano il valore
    nota: Mapped[str | None] = mapped_column(Text)
    versione_nuova_id: Mapped[str | None] = mapped_column(String(36))
    esito: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    revisione: Mapped[int] = mapped_column(Integer, default=1)  # modifica concorrente
    creato_da: Mapped[str | None] = mapped_column(String(255))
    creato_il: Mapped[datetime] = _creato()
    confermato_da: Mapped[str | None] = mapped_column(String(255))
    confermato_il: Mapped[datetime | None] = mapped_column(DateTime)
    aggiornato_il: Mapped[datetime] = mapped_column(DateTime, default=adesso, onupdate=adesso)
    eliminato_il: Mapped[datetime | None] = mapped_column(DateTime)
