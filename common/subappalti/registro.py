"""Subappalti – regole prima di salvare una riga dalla griglia (come common/affitti/registro.py)."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from sqlalchemy import func, or_, select

from common.dati_ente.modelli import Contratto, Operatore
from common.energia.registro import RegolaViolata
from common.subappalti import norme as N
from common.subappalti.modelli import DocumentoRicevuto, TipoDocumento


async def trova_contratto(sessione, testo: str) -> tuple[int, str] | None:
    """(id, codice) del contratto con questo codice o CIG, se è uno solo."""
    t = re.sub(r"\s+", "", testo.split(" – ")[0]).upper()
    if not t:
        return None
    righe = (await sessione.execute(select(Contratto.id, Contratto.codice).where(
        Contratto.valido_al.is_(None), or_(func.upper(Contratto.codice) == t, func.upper(Contratto.cig) == t)).limit(2))).all()  # fmt: skip
    return (righe[0].id, righe[0].codice or t) if len(righe) == 1 else None


async def prepara(sessione, tabella: str, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    def v(campo: str):
        return valori[campo] if campo in valori else getattr(attuale, campo, None)

    def cambia(campo: str) -> bool:
        return campo in valori and valori[campo] != getattr(attuale, campo, None)

    if tabella == "subappalti":
        await _contratto(sessione, valori, v, cambia)
        await _impresa(sessione, valori, v)
        if attuale is None and v("tipo") == N.SUBAFFIDAMENTO and not valori.get("stato"):
            valori["stato"] = N.COMUNICATO
        if v("proroga_giorni") and not (v("proroga_motivo") or "").strip():
            raise RegolaViolata("La proroga del termine vuole il motivo")
        if attuale is not None and attuale.proroga_giorni and cambia("proroga_giorni") and v("proroga_giorni"):
            raise RegolaViolata("Il termine si proroga una sola volta. Se il numero dei giorni era sbagliato, svuotalo, salva e riscrivilo")
        if v("sospeso_al") and not v("sospeso_dal"):
            raise RegolaViolata("Scrivi anche da quando il termine è sospeso")
        if v("sospeso_dal") and not (v("sospeso_motivo") or "").strip():
            raise RegolaViolata("La sospensione del termine vuole il motivo")
        for prima, dopo, testo in (("sospeso_dal", "sospeso_al", "La fine della sospensione viene prima dell'inizio"),
                                   ("data_istanza", "sospeso_dal", "La sospensione comincia prima dell'istanza"),
                                   ("data_istanza", "data_atto", "L'atto è prima dell'istanza")):  # fmt: skip
            if v(prima) and v(dopo) and v(dopo) < v(prima):
                raise RegolaViolata(testo)
        if v("data_istanza") and v("data_istanza") > date.today():
            raise RegolaViolata("La data dell'istanza è nel futuro")
        for campo, nome in (("importo", "L'importo"), ("sicurezza", "Gli oneri della sicurezza"), ("manodopera", "La manodopera")):
            if v(campo) is not None and v(campo) < 0:
                raise RegolaViolata(f"{nome}: serve un importo positivo")
        if v("importo") is not None and any(v(c) is not None and v(c) > v("importo") for c in ("sicurezza", "manodopera")):
            raise RegolaViolata("Sicurezza e manodopera sono comprese nell'importo: non possono superarlo")
    elif tabella == "subappalti_documenti":
        q = select(DocumentoRicevuto.id).where(DocumentoRicevuto.valido_al.is_(None), DocumentoRicevuto.subappalto_id == v("subappalto_id"),
                                               DocumentoRicevuto.tipo_id == v("tipo_id"))  # fmt: skip
        if attuale is not None:
            q = q.where(DocumentoRicevuto.id != attuale.id)
        if (await sessione.scalars(q.limit(1))).first() is not None:
            raise RegolaViolata("Questo documento c'è già: aggiorna la riga esistente")
    elif tabella == "subappalti_tipi_documento" and cambia("nome"):
        q = select(TipoDocumento.id).where(TipoDocumento.valido_al.is_(None), func.lower(TipoDocumento.nome) == v("nome").strip().lower())
        if attuale is not None:
            q = q.where(TipoDocumento.id != attuale.id)
        if (await sessione.scalars(q.limit(1))).first() is not None:
            raise RegolaViolata("Questo documento è già nell'elenco")
    return valori


async def _contratto(sessione, valori: dict[str, Any], v, cambia) -> None:
    """Il codice trova il contratto e il contratto scelto scrive il codice; un codice sconosciuto resta, da abbinare."""
    if cambia("contratto_id") and v("contratto_id"):
        valori["contratto"] = await sessione.scalar(select(Contratto.codice).where(Contratto.id == v("contratto_id"))) or v("contratto")
    elif (cambia("contratto") or not v("contratto_id")) and v("contratto"):
        trovato = await trova_contratto(sessione, v("contratto"))
        valori["contratto_id"] = trovato[0] if trovato else None
        if trovato:
            valori["contratto"] = trovato[1]


async def _impresa(sessione, valori: dict[str, Any], v) -> None:
    if v("impresa_cf") or not v("impresa"):
        return
    righe = (await sessione.execute(select(Operatore.partita_iva, Operatore.codice_fiscale).where(
        Operatore.valido_al.is_(None), func.lower(Operatore.denominazione) == v("impresa").strip().lower()).limit(2))).all()  # fmt: skip
    if len(righe) == 1 and (cf := righe[0].partita_iva or righe[0].codice_fiscale):
        valori["impresa_cf"] = cf


async def dopo(sessione, tabella: str, oggetto) -> None:
    """Nessun aggiornamento collegato."""


async def prima_di_eliminare(sessione, tabella: str, o) -> None:
    colonna, testo = {
        "subappalti": (DocumentoRicevuto.subappalto_id, "Il subappalto ha documenti ricevuti: toglili prima, oppure metti lo stato «Ritirato»"),
        "subappalti_tipi_documento": (DocumentoRicevuto.tipo_id, "Questo documento è già stato ricevuto per qualche subappalto: togli «Obbligatorio» invece di eliminarlo"),
    }.get(tabella, (None, ""))  # fmt: skip
    if colonna is not None and (await sessione.scalars(select(DocumentoRicevuto.id).where(DocumentoRicevuto.valido_al.is_(None), colonna == o.id).limit(1))).first():
        raise RegolaViolata(testo)
