"""Locali ad uso medico (23/12/2026, rifatto il 25/12/2026 su indicazione dell'utente): AURA archivia solo i documenti.

I locali e i loro gruppi (norma CEI 64-8, sezione 710) si gestiscono sulle planimetrie DWG, non in una tabella; le verifiche le
fanno ditte esterne. Una riga = una planimetria o un verbale, con il file collegato (documenti.py) nella cartella dell'ambito.
Il gruppo dei locali lo stabilisce il personale medico: la firma sulla planimetria si chiede da Referenti."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import Boolean, Date, String
from sqlalchemy.orm import Mapped, mapped_column

from common.manutenzione.base import InSede, RegolaViolata, Tabella, data, unito
from common.manutenzione.eventi import non_futura
from common.nocobase.modelli import BaseNocobase, _i, _id, _Sistema

SCHEDA = "manutenzione.locali_medici"
PLANIMETRIA, VERBALE = "planimetria", "verbale di verifica"


class DocumentoLocali(_Sistema, InSede, BaseNocobase):
    __tablename__ = "mt_locali_medici"

    id: Mapped[int] = _id()
    tipo: Mapped[str] = mapped_column(String(30), default=PLANIMETRIA, info=_i(
        "Documento", tipo="scelta", opzioni=[PLANIMETRIA, VERBALE], aiuto="Planimetria con i gruppi dei locali, o verbale delle verifiche"))
    data: Mapped[date] = mapped_column(Date, info=_i("Data", aiuto="Della revisione o della verifica"))
    reparto: Mapped[str | None] = mapped_column(String(100), info=_i("Reparto o piano", aiuto="Se non riguarda tutta la sede o il padiglione"))
    riferimento: Mapped[str | None] = mapped_column(String(100), info=_i("Tavola, revisione o numero"))
    ditta: Mapped[str | None] = mapped_column(String(150), info=_i("Eseguito da", aiuto="Ditta o professionista"))
    superato: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Superato", aiuto="Sì se c'è una versione più recente: resta come storico"))
    sottoscritto_da: Mapped[str | None] = mapped_column(String(100), info=_i("Sottoscritto da", aiuto="Planimetrie: il responsabile sanitario. Si compila da Referenti"))
    sottoscritto_il: Mapped[date | None] = mapped_column(Date, info=_i("Sottoscritto il"))
    protocollo: Mapped[str | None] = mapped_column(String(100), info=_i("Protocollo della firma"))


def etichetta(o: DocumentoLocali) -> str:
    return " – ".join(x for x in (o.tipo, o.riferimento, o.reparto, f"del {data(o.data):%d/%m/%Y}") if x)[:120]


async def prepara_documento(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    non_futura(valori, "data", "Data")
    non_futura(valori, "sottoscritto_il", "Sottoscritto il")
    u = unito(valori, attuale, "data", "sottoscritto_il")
    if u["sottoscritto_il"] and u["data"] and data(u["sottoscritto_il"]) < data(u["data"]):
        raise RegolaViolata("La sottoscrizione è prima della data del documento")
    return valori


TABELLE = [Tabella("mt_locali_medici", DocumentoLocali, SCHEDA, "locali_medici", "Documenti dei locali medici", etichetta,
                   ordine="data", decrescente=True, prepara=prepara_documento)]  # fmt: skip
